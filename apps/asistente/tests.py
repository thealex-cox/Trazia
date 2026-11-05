"""
Pruebas del asistente virtual. La API de Claude se simula: no se gastan créditos ni se necesita internet.

Ejecutar:  python manage.py test apps.asistente
"""

import json
from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.catalogos.models import ModeloLenguaje
from apps.cuentas.roles import ADMINISTRADOR, ANALISTA, REVISOR
from apps.proyectos.models import Cliente, Proyecto, ProyectoMiembro, RolMiembro
from apps.proyectos.tests import crear_usuario
from apps.requisitos.models import Requisito

from . import herramientas, memoria
from .formato import a_html
from .models import ConfiguracionAsistente, Conversacion, Mensaje, NotaMemoria
from .prompts import bloque_usuario


def texto(t):
    return SimpleNamespace(type='text', text=t)


def herramienta(nombre, entrada, id_='t1'):
    return SimpleNamespace(type='tool_use', name=nombre, input=entrada, id=id_)


class ClaudeFalso:
    """Devuelve las respuestas preparadas en orden y guarda lo que se le envió."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **parametros):
        self.llamadas.append(json.loads(json.dumps(parametros, default=lambda o: o.__dict__)))
        stop, contenido = self.respuestas.pop(0)
        return SimpleNamespace(stop_reason=stop, content=contenido)


class BaseAsistente(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command('cargar_catalogos', stdout=StringIO())
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cliente = Cliente.objects.create(nombre='Clínica')
        cls.citas = Proyecto.objects.create(codigo='PRY-001', nombre='Citas médicas', cliente=cliente,
                                            creado_por=cls.analista)
        cls.ajeno = Proyecto.objects.create(codigo='PRY-002', nombre='Gimnasio', cliente=cliente,
                                            creado_por=cls.analista)
        ProyectoMiembro.objects.create(proyecto=cls.citas, usuario=cls.analista, rol_en_proyecto=RolMiembro.ANALISTA)
        ProyectoMiembro.objects.create(proyecto=cls.citas, usuario=cls.revisor, rol_en_proyecto=RolMiembro.REVISOR)
        ProyectoMiembro.objects.create(proyecto=cls.ajeno, usuario=cls.analista, rol_en_proyecto=RolMiembro.ANALISTA)
        Requisito.objects.create(proyecto=cls.citas, codigo='RF-001', tipo='funcional', estado='observado',
                                 enunciado_final='El sistema deberá enviar un recordatorio de la cita.')
        Requisito.objects.create(proyecto=cls.citas, codigo='RF-002', tipo='funcional', estado='aprobado',
                                 enunciado_final='El sistema deberá registrar la cita.')
        Requisito.objects.create(proyecto=cls.ajeno, codigo='RF-001', tipo='funcional', estado='observado',
                                 enunciado_final='El sistema deberá cobrar la membresía.')
        cls.claude = ModeloLenguaje.objects.filter(proveedor__iexact='anthropic').first()

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.config = ConfiguracionAsistente.actual()
        self.config.modelo = self.claude
        self.config.save()

    def enviar(self, usuario, pregunta, conversacion=None):
        self.client.force_login(usuario)
        datos = {'texto': pregunta}
        if conversacion:
            datos['conversacion'] = conversacion
        return self.client.post(reverse('asistente:enviar'), datos)

    def con_claude(self, *respuestas):
        falso = ClaudeFalso(*respuestas)
        parches = [mock.patch('apps.nlp.claude.disponible', return_value=True),
                   mock.patch('apps.nlp.claude._cliente', return_value=falso),
                   mock.patch.object(memoria, 'actualizar_en_segundo_plano')]
        for p in parches:
            p.start()
            self.addCleanup(p.stop)
        return falso


class ChatTests(BaseAsistente):

    def test_sin_clave_responde_con_preguntas_frecuentes(self):
        with mock.patch('apps.nlp.claude.disponible', return_value=False):
            r = self.enviar(self.analista, '¿Qué es EARS?').json()
        self.assertIn('Easy Approach', r['mensaje']['html'])
        self.assertFalse(r['mensaje']['con_ia'])
        self.assertIn('ANTHROPIC_API_KEY', r['aviso'])
        conversacion = Conversacion.objects.get()
        self.assertEqual(conversacion.titulo, '¿Qué es EARS?')
        self.assertEqual(conversacion.mensajes.count(), 2)

    def test_claude_consulta_los_proyectos_con_herramientas(self):
        falso = self.con_claude(
            ('tool_use', [herramienta('buscar_requisitos', {'estado': 'observado'})]),
            ('end_turn', [texto('Tienes **1** requisito observado: [RF-001](/requisitos/proyecto/1/RF-001/).')]),
        )
        r = self.enviar(self.revisor, '¿Qué requisitos tengo observados?').json()
        self.assertTrue(r['mensaje']['con_ia'])
        self.assertIn('<strong>1</strong>', r['mensaje']['html'])
        self.assertEqual(r['mensaje']['consultas'], ['requisitos'])
        # El resultado de la herramienta solo trae el proyecto que el revisor puede ver
        resultado = json.loads(falso.llamadas[1]['messages'][-1]['content'][0]['content'])
        self.assertEqual([x['proyecto'] for x in resultado['requisitos']], ['PRY-001'])
        # Prompt: base cacheado + contexto del usuario; herramientas enviadas
        sistema = falso.llamadas[0]['system']
        self.assertEqual(sistema[0]['cache_control'], {'type': 'ephemeral'})
        self.assertIn('Revisor', sistema[1]['text'])
        self.assertEqual(len(falso.llamadas[0]['tools']), len(herramientas.DEFINICIONES))

    def test_sin_acceso_a_proyectos_no_envia_herramientas(self):
        self.config.leer_proyectos = False
        self.config.save()
        falso = self.con_claude(('end_turn', [texto('Hola')]))
        self.enviar(self.analista, 'Hola')
        self.assertNotIn('tools', falso.llamadas[0])

    def test_error_de_la_api_responde_con_preguntas_frecuentes(self):
        from apps.nlp.claude import ErrorClaude
        self.con_claude()
        with mock.patch('apps.asistente.claude_chat.conversar', side_effect=ErrorClaude('Sin conexión.')):
            r = self.enviar(self.analista, '¿Qué es MoSCoW?').json()
        self.assertIn('Must', r['mensaje']['html'])
        self.assertIn('Sin conexión.', r['aviso'])

    def test_sigue_la_conversacion_y_limita_el_contexto(self):
        self.config.max_mensajes_contexto = 3
        self.config.save()
        falso = self.con_claude(*[('end_turn', [texto(f'Respuesta {i}')]) for i in range(3)])
        primera = self.enviar(self.analista, 'Uno').json()['conversacion']['id']
        self.enviar(self.analista, 'Dos', primera)
        self.enviar(self.analista, 'Tres', primera)
        self.assertEqual(Conversacion.objects.count(), 1)
        enviados = falso.llamadas[-1]['messages']
        self.assertLessEqual(len(enviados), 3)
        self.assertEqual(enviados[0]['role'], 'user')  # siempre empieza con el usuario
        self.assertEqual(enviados[-1]['content'], 'Tres')

    def test_guarda_solo_las_ultimas_conversaciones(self):
        self.config.max_conversaciones = 2
        self.config.save()
        with mock.patch('apps.nlp.claude.disponible', return_value=False):
            for pregunta in ('Primera', 'Segunda', 'Tercera'):
                self.enviar(self.analista, pregunta)
        self.assertEqual(list(Conversacion.objects.values_list('titulo', flat=True)), ['Tercera', 'Segunda'])

    def test_cada_usuario_ve_solo_sus_conversaciones(self):
        with mock.patch('apps.nlp.claude.disponible', return_value=False):
            id_ = self.enviar(self.analista, 'Hola').json()['conversacion']['id']
        self.client.force_login(self.revisor)
        self.assertEqual(self.client.get(reverse('asistente:conversacion', args=[id_])).status_code, 404)
        self.assertEqual(self.client.get(reverse('asistente:conversaciones')).json()['conversaciones'], [])
        self.assertEqual(self.enviar(self.revisor, 'Hola', id_).status_code, 404)
        self.client.force_login(self.analista)
        detalle = self.client.get(reverse('asistente:conversacion', args=[id_])).json()
        self.assertEqual([m['rol'] for m in detalle['mensajes']], ['user', 'assistant'])
        self.client.post(reverse('asistente:eliminar', args=[id_]))
        self.assertFalse(Conversacion.objects.exists())

    def test_pregunta_vacia(self):
        self.assertEqual(self.enviar(self.analista, '   ').status_code, 400)


class HerramientasTests(BaseAsistente):

    def test_solo_ve_proyectos_visibles(self):
        nombres = [p['codigo'] for p in herramientas.listar_proyectos(self.revisor)['proyectos']]
        self.assertEqual(nombres, ['PRY-001'])
        texto_json, error = herramientas.ejecutar(self.revisor, 'ver_requisito', {'proyecto': 'PRY-002', 'codigo': 'RF-001'})
        self.assertTrue(error)
        self.assertIn('No hay un proyecto', texto_json)

    def test_resumen_y_detalle(self):
        resumen = herramientas.resumen_proyecto(self.analista, 'citas medicas')  # por nombre y sin tildes
        self.assertEqual(resumen['codigo'], 'PRY-001')
        self.assertEqual(resumen['por_estado'], {'Observado': 1, 'Aprobado': 1})
        detalle = herramientas.resumen_proyecto(self.analista, 'PRY-001')
        self.assertEqual(detalle['total_requisitos'], 2)
        req = herramientas.ver_requisito(self.analista, 'PRY-001', 'rf-001')
        self.assertEqual(req['estado'], 'Observado')
        self.assertTrue(req['url'].endswith('/RF-001/'))

    def test_argumentos_desconocidos_se_ignoran(self):
        texto_json, error = herramientas.ejecutar(self.analista, 'buscar_requisitos', {'texto': 'recordatorio', 'x': 1})
        self.assertFalse(error)
        self.assertEqual(json.loads(texto_json)['total'], 1)


class MemoriaTests(BaseAsistente):

    def test_actualiza_notas_con_limite_y_sin_repetir(self):
        self.config.max_notas_memoria = 2
        self.config.save()
        conversacion = Conversacion.objects.create(usuario=self.analista, titulo='x')
        Mensaje.objects.create(conversacion=conversacion, rol='user', texto='Prefiero respuestas cortas')
        NotaMemoria.objects.create(usuario=self.analista, texto='Vieja')
        respuesta = {'notas': ['Prefiere respuestas cortas', 'Prefiere respuestas cortas', 'Trabaja en Citas', 'Otra']}
        with mock.patch('apps.nlp.claude.pedir_json', return_value=respuesta) as pedir:
            notas = memoria.actualizar(conversacion, self.config)
        self.assertEqual(notas, ['Prefiere respuestas cortas', 'Trabaja en Citas'])
        self.assertIn('Vieja', pedir.call_args.args[2])  # se le pasaron las notas existentes
        self.assertEqual(memoria.notas_de(self.analista), notas)
        conversacion.refresh_from_db()
        self.assertEqual(conversacion.revisados_memoria, 1)
        self.assertFalse(memoria.pendiente(conversacion, minimo=1))

    def test_se_programa_cada_tres_mensajes(self):
        self.con_claude(*[('end_turn', [texto('ok')]) for _ in range(3)])
        id_ = self.enviar(self.analista, 'Uno').json()['conversacion']['id']
        self.enviar(self.analista, 'Dos', id_)
        memoria.actualizar_en_segundo_plano.assert_not_called()
        self.enviar(self.analista, 'Tres', id_)
        memoria.actualizar_en_segundo_plano.assert_called_once()

    def test_la_memoria_va_en_el_prompt_y_se_ve_en_el_perfil(self):
        NotaMemoria.objects.create(usuario=self.analista, texto='Trabaja en el proyecto Citas')
        contexto = bloque_usuario(self.analista, ANALISTA, self.citas, memoria.notas_de(self.analista), True)
        self.assertIn('Trabaja en el proyecto Citas', contexto)
        self.assertIn('PRY-001', contexto)
        self.client.force_login(self.analista)
        self.assertContains(self.client.get(reverse('cuentas:perfil')), 'Trabaja en el proyecto Citas')
        self.client.post(reverse('asistente:borrar_memoria'))
        self.assertFalse(NotaMemoria.objects.exists())


class ConfiguracionTests(BaseAsistente):

    def test_solo_el_administrador_configura(self):
        self.client.force_login(self.analista)
        self.assertEqual(self.client.get(reverse('asistente:configuracion')).status_code, 403)
        self.client.force_login(self.admin)
        pagina = self.client.get(reverse('asistente:configuracion'))
        self.assertContains(pagina, 'Prompt del sistema')
        self.assertContains(pagina, 'ANTHROPIC_API_KEY')

    def test_guardar_y_validar_limites(self):
        self.client.force_login(self.admin)
        datos = {'prompt_sistema': 'Sé breve.', 'modelo': self.claude.pk, 'esfuerzo': 'medium', 'max_tokens': 3000,
                 'leer_proyectos': 'on', 'max_conversaciones': 10, 'max_mensajes_contexto': 12, 'max_notas_memoria': 5}
        self.client.post(reverse('asistente:configuracion'), datos)
        self.config.refresh_from_db()
        self.assertEqual((self.config.prompt_sistema, self.config.max_conversaciones, self.config.memoria_activa),
                         ('Sé breve.', 10, False))
        respuesta = self.client.post(reverse('asistente:configuracion'), {**datos, 'max_conversaciones': 500})
        self.assertContains(respuesta, 'Debe estar entre 1 y 100')


class FormatoTests(TestCase):

    def test_escapa_html_y_solo_acepta_enlaces_internos(self):
        html = a_html('**ok** <script>x</script> [a](/proyectos/) [b](//malo.com) [c](javascript:x) [d](/\\malo.com)')
        self.assertIn('<strong>ok</strong>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('<a href="/proyectos/">a</a>', html)
        self.assertEqual(html.count('<a '), 1)

    def test_listas_y_parrafos(self):
        self.assertEqual(a_html('Hola\n- uno\n- dos\n\nFin'), '<p>Hola</p><ul><li>uno</li><li>dos</li></ul><p>Fin</p>')

    def test_citas_y_cursiva(self):
        self.assertEqual(a_html('Texto\n> «cita» con *énfasis*\n2 * 3 * 4'),
                         '<p>Texto</p><blockquote>«cita» con <em>énfasis</em></blockquote><p>2 * 3 * 4</p>')
