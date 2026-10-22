"""
Pruebas de la Parte 4: ejecución del pipeline (fases 1-3) y su pantalla.

Ejecutar:  python manage.py test apps.proyectos
"""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.catalogos.models import ModeloLenguaje, ReglaLexica, TipoFuente
from apps.core.opciones import EstadoEjecucion, EstadoFlujo
from apps.cuentas.roles import ANALISTA, REVISOR
from apps.requisitos.models import Defecto, FragmentoOrigen, Requisito

from . import pipeline
from .models import Cliente, FuenteTexto, Proyecto, ProyectoMiembro, RolMiembro
from .tests import crear_usuario

MINUTA = (
    "Reunión con la Dra. León – 28/09/2026.\n"
    "Bueno, la idea es que los pacientes puedan sacar su cita desde el celular. "
    "Que el sistema sea rápido, que no se demore mucho al cargar los horarios. "
    "Cuando el paciente agende, le debería llegar un correo con la confirmación. "
    "(Interrupción: café, se retoma a los 5 minutos.)"
)
ENTREVISTA = "La recepcionista necesita registrar a los pacientes que llaman por teléfono."


class BasePipeline(TestCase):
    """Proyecto con analista y revisor, catálogos cargados y el modelo simulado."""

    @classmethod
    def setUpTestData(cls):
        call_command('cargar_catalogos', stdout=StringIO())
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cls.proyecto = Proyecto.objects.create(
            codigo='PRY-001', nombre='Citas', cliente=Cliente.objects.create(nombre='Clínica'),
            creado_por=cls.analista)
        ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=cls.analista, rol_en_proyecto=RolMiembro.ANALISTA)
        ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=cls.revisor, rol_en_proyecto=RolMiembro.REVISOR)
        cls.modelo = ModeloLenguaje.objects.get(identificador_api='simulado')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.client.force_login(self.analista)

    def fuente(self, contenido):
        return FuenteTexto.objects.create(
            proyecto=self.proyecto, tipo_fuente=TipoFuente.objects.first(), medio_carga='texto',
            contenido=contenido, cargado_por=self.analista)

    def ejecutar(self, *fuentes):
        return pipeline.ejecutar(self.proyecto, self.analista, list(fuentes), self.modelo)


class PipelineTests(BasePipeline):

    # --- Orquestador ---

    def test_ejecuta_fases_1_a_4_y_la_4_espera_al_analista(self):
        ejecucion = self.ejecutar(self.fuente(MINUTA))
        self.assertEqual(ejecucion.estado, EstadoEjecucion.EN_CURSO)
        estados = list(ejecucion.fases.order_by('fase_pipeline__numero').values_list('estado', flat=True))
        self.assertEqual(estados, ['completada'] * 3 + ['en_curso'] + ['pendiente'] * 2)
        self.assertEqual(ejecucion.fases.get(fase_pipeline__numero=4).resumen_resultado, '0 de 3 validados por el analista')
        self.assertEqual(FragmentoOrigen.objects.filter(es_ruido=True).count(), 2)
        codigos = sorted(Requisito.objects.values_list('codigo', flat=True))
        self.assertEqual(codigos, ['RF-001', 'RF-002', 'RNF-001'])
        rnf = Requisito.objects.get(codigo='RNF-001')
        self.assertEqual(rnf.subcaracteristica_calidad.nombre, 'Comportamiento temporal')
        self.assertEqual({d.termino for d in rnf.defectos.all()}, {'rápido', 'mucho'})
        self.assertEqual(rnf.fragmentos.get().texto[:15], 'Que el sistema ')  # trazabilidad
        self.assertTrue(self.proyecto.actores.filter(nombre='Paciente').exists())

    def test_segunda_ejecucion_continua_los_codigos(self):
        self.ejecutar(self.fuente(MINUTA))
        self.ejecutar(self.fuente(ENTREVISTA))
        self.assertTrue(Requisito.objects.filter(codigo='RF-003', actor__nombre='Recepcionista').exists())

    def test_regla_desactivada_no_se_aplica(self):
        ReglaLexica.objects.filter(codigo='RL-05').update(activa=False)  # debería, podría...
        self.ejecutar(self.fuente(MINUTA))
        self.assertFalse(Defecto.objects.filter(termino='debería').exists())

    def test_error_deshace_todo_y_registra_ejecucion_fallida(self):
        with mock.patch('apps.nlp.analizador.analizar', side_effect=RuntimeError('modelo roto')):
            ejecucion = self.ejecutar(self.fuente(MINUTA))
        self.assertEqual(ejecucion.estado, EstadoEjecucion.FALLIDA)
        self.assertIn('modelo roto', ejecucion.fases.get().resumen_resultado)
        self.assertFalse(Requisito.objects.exists())
        self.assertFalse(FragmentoOrigen.objects.exists())

    # --- Pantalla ---

    def test_pantalla_ejecuta_solo_textos_pendientes(self):
        procesada = self.fuente(MINUTA)
        self.ejecutar(procesada)
        nueva = self.fuente(ENTREVISTA)
        url = reverse('proyectos:pipeline', args=[self.proyecto.pk])
        self.assertEqual(list(self.client.get(url).context['form'].fields['fuentes'].queryset), [nueva])
        respuesta = self.client.post(url, {'fuentes': [nueva.pk], 'modelo_lenguaje': self.modelo.pk,
                                           'filtrar_ruido': 'on', 'segmentar_oraciones': 'on',
                                           'detectar_actores': 'on'})
        self.assertRedirects(respuesta, url)
        self.assertEqual(self.proyecto.ejecuciones.count(), 2)

    def test_reprocesar_reemplaza_resultados(self):
        self.ejecutar(self.fuente(MINUTA))
        self.client.post(reverse('proyectos:reprocesar', args=[self.proyecto.pk]))
        self.assertEqual(self.proyecto.ejecuciones.count(), 1)
        self.assertEqual(Requisito.objects.count(), 3)  # mismos códigos, sin duplicados
        self.assertTrue(Requisito.objects.filter(codigo='RF-001').exists())

    def test_no_reprocesa_si_hay_requisitos_en_revision(self):
        self.ejecutar(self.fuente(MINUTA))
        Requisito.objects.filter(codigo='RF-001').update(estado=EstadoFlujo.EN_REVISION)
        self.client.post(reverse('proyectos:reprocesar', args=[self.proyecto.pk]))
        self.assertTrue(Requisito.objects.filter(codigo='RF-001', estado=EstadoFlujo.EN_REVISION).exists())

    def test_revisor_no_accede_al_pipeline_pero_ve_los_requisitos(self):
        self.ejecutar(self.fuente(MINUTA))
        self.client.force_login(self.revisor)
        self.assertEqual(self.client.get(reverse('proyectos:pipeline', args=[self.proyecto.pk])).status_code, 403)
        lista = self.client.get(reverse('requisitos:lista', args=[self.proyecto.pk]), {'tipo': 'no_funcional'})
        self.assertEqual([r.codigo for r in lista.context['requisitos']], ['RNF-001'])


class PipelineConClaudeTests(BasePipeline):
    """Fases 2 y 4 con Claude (API simulada con un mock: sin costo)."""

    def test_ejecuta_con_claude_en_dos_llamadas(self):
        import json
        import os
        from types import SimpleNamespace

        from apps.nlp import claude
        from apps.requisitos.models import SugerenciaEars

        def responder(**peticion):
            llamadas.append(peticion)
            if 'clasificaciones' in peticion['output_config']['format']['schema']['properties']:
                datos = {'clasificaciones': [
                    {'indice': i, 'tipo': 'funcional', 'caracteristica': 'Adecuación funcional',
                     'subcaracteristica': 'Corrección funcional', 'justificacion': 'Función.'} for i in range(3)]}
            else:
                datos = {'propuestas': [{'indice': i, 'patron': 'Ubicuo', 'texto': f'El sistema deberá hacer {i}.'}
                                        for i in range(3)]}
            return SimpleNamespace(stop_reason='end_turn',
                                   content=[SimpleNamespace(type='text', text=json.dumps(datos))])

        llamadas = []
        cliente = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=responder)))
        modelo = ModeloLenguaje.objects.get(proveedor='Anthropic')
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'clave-de-prueba'}), \
                mock.patch.object(claude, '_cliente', return_value=cliente):
            ejecucion = pipeline.ejecutar(self.proyecto, self.analista, [self.fuente(MINUTA)], modelo)

        self.assertEqual(ejecucion.estado, EstadoEjecucion.EN_CURSO)
        self.assertEqual(len(llamadas), 2)                                  # fase 2 + fase 4, por lotes
        self.assertEqual(set(Requisito.objects.values_list('subcaracteristica_calidad__nombre', flat=True)),
                         {'Corrección funcional'})
        self.assertEqual(SugerenciaEars.objects.filter(modelo_lenguaje=modelo).count(), 3)
        self.assertIn('[0] ', llamadas[1]['messages'][0]['content'])

    def test_sin_clave_avisa_y_no_crea_ejecucion(self):
        import os
        modelo = ModeloLenguaje.objects.get(proveedor='Anthropic')
        fuente = self.fuente(MINUTA)
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': '', 'ANTHROPIC_AUTH_TOKEN': ''}):
            respuesta = self.client.post(reverse('proyectos:pipeline', args=[self.proyecto.pk]), {
                'fuentes': [fuente.pk], 'modelo_lenguaje': modelo.pk, 'filtrar_ruido': 'on',
                'segmentar_oraciones': 'on', 'detectar_actores': 'on'}, follow=True)
        self.assertContains(respuesta, 'ANTHROPIC_API_KEY')
        self.assertFalse(self.proyecto.ejecuciones.exists())

    def test_regenerar_con_claude_sin_clave_muestra_el_error(self):
        import os
        self.ejecutar(self.fuente(MINUTA))
        self.proyecto.ejecuciones.update(modelo_lenguaje=ModeloLenguaje.objects.get(proveedor='Anthropic'))
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': '', 'ANTHROPIC_AUTH_TOKEN': ''}):
            respuesta = self.client.post(reverse('requisitos:decision_ears', args=[self.proyecto.pk, 'RF-001']),
                                         {'accion': 'regenerar'}, follow=True)
        self.assertContains(respuesta, 'ANTHROPIC_API_KEY')
