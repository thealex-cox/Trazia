"""
Pruebas de la Parte 5: normalización EARS y validación del analista.

Ejecutar:  python manage.py test apps.requisitos apps.nlp
"""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.catalogos.models import ModeloLenguaje, PatronEars, TipoFuente
from apps.core.opciones import EstadoEjecucion, EstadoFlujo
from apps.cuentas.roles import ANALISTA, REVISOR
from apps.nlp import ears
from apps.proyectos import pipeline
from apps.proyectos.models import Cliente, FuenteTexto, Proyecto, ProyectoMiembro, RolMiembro
from apps.proyectos.tests import crear_usuario

from .models import DecisionSugerencia, FragmentoOrigen, Requisito

COMPLETO = 'El sistema deberá responder a la consulta de los horarios en un tiempo máximo de 2 segundos.'

MINUTA = (
    "Bueno, la idea es que los pacientes puedan sacar su cita desde el celular. "
    "Que el sistema sea rápido, que no se demore mucho al cargar los horarios. "
    "Cuando el paciente agende, le debería llegar un correo con la confirmación."
)


class GeneradorEarsTests(SimpleTestCase):

    def datos(self, **cambios):
        base = dict(tipo='funcional', subcaracteristica='Completitud funcional', actor='Paciente',
                    accion='sacar', objeto='cita', condicion='')
        return ears.DatosRequisito(**{**base, **cambios})

    def test_patron_segun_la_condicion(self):
        self.assertEqual(ears.detectar_patron(''), ears.UBICUO)
        self.assertEqual(ears.detectar_patron('Cuando el paciente agende'), ears.EVENTO)
        self.assertEqual(ears.detectar_patron('Si el pago falla'), ears.NO_DESEADO)
        self.assertEqual(ears.detectar_patron('Mientras la cita esté pendiente'), ears.ESTADO)

    def test_ubicuo_con_actor_y_verbo_normalizado(self):
        p = ears.proponer(self.datos())
        self.assertEqual(p.texto, 'El sistema deberá permitir al paciente registrar la cita.')

    def test_evento_usa_la_condicion(self):
        p = ears.proponer(self.datos(actor='Sistema', accion='llegar', objeto='correo',
                                     condicion='Cuando el paciente agende'))
        self.assertEqual(p.texto, 'Cuando el paciente agende, el sistema deberá enviar el correo.')

    def test_no_funcional_deja_marcadores_medibles(self):
        p = ears.proponer(self.datos(tipo='no_funcional', subcaracteristica='Comportamiento temporal',
                                     actor='Sistema', accion='demorar', objeto='horarios'))
        self.assertIn('[N] segundos', p.texto)
        self.assertTrue(ears.tiene_marcadores(p.texto))

    def test_patron_forzado_sin_condicion_usa_marcador(self):
        p = ears.proponer(self.datos(), ears.EVENTO)
        self.assertTrue(p.texto.startswith('Cuando [disparador], el sistema deberá'))


class BaseRequisitos(TestCase):
    """Proyecto con una minuta procesada por el pipeline: RF-001, RF-002 y RNF-001 sin validar."""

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

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.client.force_login(self.analista)
        fuente = FuenteTexto.objects.create(
            proyecto=self.proyecto, tipo_fuente=TipoFuente.objects.first(), medio_carga='texto',
            contenido=MINUTA, cargado_por=self.analista)
        self.ejecucion = pipeline.ejecutar(self.proyecto, self.analista, [fuente],
                                           ModeloLenguaje.objects.get(identificador_api='simulado'))

    def url(self, codigo, nombre='decision_ears'):
        return reverse(f'requisitos:{nombre}', args=[self.proyecto.pk, codigo])

    def fase4(self):
        return self.ejecucion.fases.get(fase_pipeline__numero=4)

    def preparar(self):
        """Deja los 3 requisitos listos para revisión: EARS validado, fase 5 y sin [marcadores]."""
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.client.post(self.url(codigo), {'accion': 'aceptar'})
        self.client.post(reverse('proyectos:organizar', args=[self.proyecto.pk]))
        self.client.post(self.url('RNF-001'), {'accion': 'editar', 'texto': COMPLETO})
        Requisito.objects.get(codigo='RNF-001').criterios.update(
            dado='hay 50 usuarios conectados', entonces='la respuesta llega en 2 segundos o menos')

    def enviar_todos(self):
        return self.client.post(reverse('revision:enviar_listos', args=[self.proyecto.pk]))


class ValidacionAnalistaTests(BaseRequisitos):

    def test_pipeline_genera_una_sugerencia_por_requisito(self):
        for r in Requisito.objects.all():
            self.assertEqual(r.sugerencias.filter(decision=DecisionSugerencia.PENDIENTE).count(), 1)
        rf2 = Requisito.objects.get(codigo='RF-002')
        self.assertEqual(rf2.patron_ears.nombre, 'Dirigido por evento')

    def test_aceptar_fija_enunciado_y_resuelve_defectos(self):
        self.client.post(self.url('RF-002'), {'accion': 'aceptar'})
        rf2 = Requisito.objects.get(codigo='RF-002')
        self.assertEqual(rf2.enunciado_final, 'Cuando el paciente agende, el sistema deberá enviar el correo.')
        self.assertEqual(rf2.sugerencias.get().decision, DecisionSugerencia.ACEPTADA)
        self.assertTrue(rf2.defectos.get(termino='debería').resuelto)  # «debería» ya no está
        self.assertEqual(self.fase4().resumen_resultado, '1 de 3 validados por el analista')

    def test_editar_valida_el_texto(self):
        self.client.post(self.url('RF-001'), {'accion': 'editar', 'texto': 'Que se puedan sacar citas'})
        self.assertEqual(Requisito.objects.get(codigo='RF-001').enunciado_final, '')
        texto = 'El sistema deberá permitir al paciente registrar una cita desde su teléfono móvil.'
        self.client.post(self.url('RF-001'), {'accion': 'editar', 'texto': texto})
        rf1 = Requisito.objects.get(codigo='RF-001')
        self.assertEqual(rf1.enunciado_final, texto)
        self.assertEqual(rf1.sugerencias.get().decision, DecisionSugerencia.EDITADA)

    def test_regenerar_con_otro_patron(self):
        evento = PatronEars.objects.get(nombre='Dirigido por evento')
        self.client.post(self.url('RF-001'), {'accion': 'regenerar', 'patron': evento.pk})
        rf1 = Requisito.objects.get(codigo='RF-001')
        decisiones = list(rf1.sugerencias.order_by('creado_en').values_list('decision', flat=True))
        self.assertEqual(decisiones, [DecisionSugerencia.RECHAZADA, DecisionSugerencia.PENDIENTE])
        self.assertTrue(rf1.sugerencias.first().texto.startswith('Cuando [disparador]'))
        self.assertEqual(rf1.patron_ears, evento)

    def test_rechazar_deja_el_requisito_sin_validar(self):
        self.client.post(self.url('RF-001'), {'accion': 'rechazar'})
        rf1 = Requisito.objects.get(codigo='RF-001')
        self.assertEqual(rf1.enunciado_final, '')
        self.assertFalse(rf1.sugerencias.filter(decision=DecisionSugerencia.PENDIENTE).exists())

    def test_validar_todos_completa_la_fase_4(self):
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.client.post(self.url(codigo), {'accion': 'aceptar'})
        self.assertEqual(self.fase4().estado, EstadoEjecucion.COMPLETADA)

    def test_descartar_borra_y_marca_ruido(self):
        self.client.post(self.url('RF-001', 'descartar'))
        self.assertFalse(Requisito.objects.filter(codigo='RF-001').exists())
        self.assertEqual(FragmentoOrigen.objects.filter(es_ruido=True).count(), 1)
        self.assertEqual(self.fase4().resumen_resultado, '0 de 2 validados por el analista')

    def test_atributos_crean_modulo_y_actor(self):
        self.client.post(self.url('RF-001', 'atributos'), {
            'tipo': 'funcional', 'accion': 'registrar', 'objeto': 'cita', 'condicion': '',
            'prioridad': 'must', 'actor_nombre': 'paciente', 'modulo_nombre': 'Agendamiento'})
        rf1 = Requisito.objects.get(codigo='RF-001')
        self.assertEqual((rf1.modulo.nombre, rf1.actor.nombre, rf1.prioridad), ('Agendamiento', 'Paciente', 'must'))

    def test_continuar_salta_al_siguiente_pendiente(self):
        respuesta = self.client.post(self.url('RF-001'), {'accion': 'aceptar', 'continuar': '1'})
        self.assertRedirects(respuesta, reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-002']))

    def test_revisor_ve_el_detalle_pero_no_edita(self):
        self.client.force_login(self.revisor)
        detalle = self.client.get(reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))
        self.assertEqual(detalle.status_code, 200)
        self.assertFalse(detalle.context['editable'])
        self.assertEqual(self.client.post(self.url('RF-001'), {'accion': 'aceptar'}).status_code, 403)

    def test_requisito_en_revision_no_se_edita(self):
        Requisito.objects.filter(codigo='RF-001').update(estado=EstadoFlujo.EN_REVISION)
        self.client.post(self.url('RF-001'), {'accion': 'aceptar'})
        self.assertEqual(Requisito.objects.get(codigo='RF-001').enunciado_final, '')


class OrganizacionModularTests(BaseRequisitos):
    """Fase 5: módulos, MoSCoW y criterios Given-When-Then."""

    def validar_todos(self):
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.client.post(self.url(codigo), {'accion': 'aceptar'})

    def organizar(self):
        return self.client.post(reverse('proyectos:organizar', args=[self.proyecto.pk]))

    def test_no_organiza_sin_validar_los_enunciados(self):
        self.organizar()
        self.assertFalse(Requisito.objects.exclude(modulo=None).exists())

    def test_asigna_modulo_prioridad_y_criterio(self):
        self.validar_todos()
        self.organizar()
        datos = {r.codigo: (r.modulo.nombre, r.prioridad, r.criterios.count())
                 for r in Requisito.objects.select_related('modulo')}
        self.assertEqual(datos, {
            'RF-001': ('Gestión de citas', 'must', 1),     # "la idea es que"
            'RF-002': ('Notificaciones', 'should', 1),     # "debería"
            'RNF-001': ('Rendimiento', 'should', 1),
        })
        fase5 = self.ejecucion.fases.get(fase_pipeline__numero=5)
        self.assertEqual(fase5.estado, EstadoEjecucion.COMPLETADA)
        self.assertIn('3 módulos', fase5.resumen_resultado)

    def test_respeta_lo_que_el_analista_ya_decidio(self):
        self.validar_todos()
        self.client.post(self.url('RF-001', 'atributos'), {
            'tipo': 'funcional', 'accion': 'registrar', 'objeto': 'cita', 'condicion': '',
            'prioridad': 'could', 'actor_nombre': 'Paciente', 'modulo_nombre': 'Agendamiento'})
        self.organizar()
        self.organizar()  # repetirla no duplica criterios
        rf1 = Requisito.objects.get(codigo='RF-001')
        self.assertEqual((rf1.modulo.nombre, rf1.prioridad, rf1.criterios.count()), ('Agendamiento', 'could', 1))

    def test_crud_de_criterios(self):
        rf1 = Requisito.objects.get(codigo='RF-001')
        datos = {'dado': 'el paciente inició sesión', 'cuando': 'confirma la cita', 'entonces': 'la cita queda registrada'}
        self.client.post(reverse('requisitos:nuevo_criterio', args=[self.proyecto.pk, 'RF-001']), datos)
        self.client.post(reverse('requisitos:nuevo_criterio', args=[self.proyecto.pk, 'RF-001']), datos)
        self.assertEqual(list(rf1.criterios.values_list('orden', flat=True)), [1, 2])
        primero = rf1.criterios.first()
        self.client.post(reverse('requisitos:editar_criterio', args=[self.proyecto.pk, 'RF-001', primero.pk]),
                         {**datos, 'entonces': 'la cita queda en estado Agendada'})
        primero.refresh_from_db()
        self.assertEqual(primero.entonces, 'la cita queda en estado Agendada')
        self.client.post(reverse('requisitos:eliminar_criterio', args=[self.proyecto.pk, 'RF-001', primero.pk]))
        self.assertEqual(rf1.criterios.count(), 1)

    def test_revisor_no_edita_criterios(self):
        self.client.force_login(self.revisor)
        respuesta = self.client.post(reverse('requisitos:nuevo_criterio', args=[self.proyecto.pk, 'RF-001']),
                                     {'dado': 'a', 'cuando': 'b', 'entonces': 'c'})
        self.assertEqual(respuesta.status_code, 403)


@mock.patch('apps.nlp.claude.disponible', return_value=False)  # sin clave: se usan las reglas
class CriteriosSugeridosTests(BaseRequisitos):
    """Botón «Sugerir con IA»: propone criterios que el analista revisa antes de agregarlos."""

    def sugerir(self, codigo='RF-001', **datos):
        return self.client.post(self.url(codigo, 'sugerir_criterios'), datos)

    def sugeridos(self, codigo='RF-001'):
        return self.client.get(self.url(codigo, 'detalle')).context['criterios_sugeridos']

    def test_requiere_el_enunciado_validado(self, _):
        self.sugerir()
        self.assertIsNone(self.sugeridos())

    def test_sugiere_sin_guardar_y_el_analista_agrega(self, _):
        self.client.post(self.url('RF-001'), {'accion': 'aceptar'})
        self.sugerir()
        sugeridos = self.sugeridos()
        self.assertEqual(sugeridos['modelo'], 'Simulado (reglas)')
        _, propuesta, _ = sugeridos['lista'][0]
        rf1 = Requisito.objects.get(codigo='RF-001')
        self.assertEqual(rf1.criterios.count(), 0)          # nada se guarda solo
        self.client.post(self.url('RF-001', 'nuevo_criterio'), {**propuesta, 'sugerencia': '0'})
        self.assertEqual(rf1.criterios.count(), 1)
        self.assertIsNone(self.sugeridos())                  # la sugerencia usada desaparece
        self.sugerir()                                       # la misma propuesta ya no se repite
        self.assertIsNone(self.sugeridos())

    def test_descartar_sugerencias(self, _):
        self.client.post(self.url('RF-001'), {'accion': 'aceptar'})
        self.sugerir()
        self.sugerir(accion='descartar')
        self.assertIsNone(self.sugeridos())

    def test_revisor_no_pide_sugerencias(self, _):
        self.client.force_login(self.revisor)
        self.assertEqual(self.sugerir().status_code, 403)


@mock.patch('apps.nlp.claude.disponible', return_value=False)  # sin clave: se usan las reglas
class OrganizacionSugeridaTests(BaseRequisitos):
    """«Sugerir con IA» de módulo y prioridad: rellena el formulario sin guardar."""

    def test_rellena_el_formulario_sin_guardar(self, _):
        self.client.post(self.url('RF-002'), {'accion': 'aceptar'})
        self.client.post(self.url('RF-002', 'sugerir_organizacion'))
        contexto = self.client.get(self.url('RF-002', 'detalle')).context
        sugerida = contexto['organizacion_sugerida']
        self.assertEqual((sugerida['modulo'], sugerida['prioridad']), ('Notificaciones', 'should'))
        self.assertIn('debería', sugerida['justificacion'])
        self.assertEqual(contexto['form_atributos']['modulo_nombre'].value(), 'Notificaciones')
        rf2 = Requisito.objects.get(codigo='RF-002')
        self.assertIsNone(rf2.modulo)                       # no se guarda hasta «Guardar atributos»
        self.assertIsNone(self.client.get(self.url('RF-002', 'detalle')).context['organizacion_sugerida'])

    def test_requiere_el_enunciado_validado(self, _):
        self.client.post(self.url('RF-002', 'sugerir_organizacion'))
        self.assertIsNone(self.client.get(self.url('RF-002', 'detalle')).context['organizacion_sugerida'])

    def test_con_reglas_no_propone_atributos_iso(self, _):
        self.client.post(self.url('RF-002'), {'accion': 'aceptar'})
        self.client.post(self.url('RF-002', 'sugerir_organizacion'))
        respuesta = self.client.get(self.url('RF-002', 'detalle'))
        self.assertFalse(respuesta.context['organizacion_sugerida']['con_atributos_iso'])
        self.assertContains(respuesta, 'El modelo simulado no propone justificación')
        self.assertIsNone(respuesta.context['form_atributos']['riesgo'].value() or None)


class AtributosIsoTests(BaseRequisitos):
    """Justificación, riesgo, dificultad y dependencias (ISO/IEC/IEEE 29148, 5.2.8)."""

    def guardar(self, codigo, **datos):
        r = Requisito.objects.get(codigo=codigo)
        base = {'tipo': r.tipo, 'subcaracteristica_calidad': r.subcaracteristica_calidad_id or '',
                'accion': r.accion, 'objeto': r.objeto, 'condicion': r.condicion, 'prioridad': r.prioridad,
                'actor_nombre': r.actor.nombre if r.actor else '', 'modulo_nombre': ''}
        return self.client.post(self.url(codigo, 'atributos'), {**base, **datos})

    def test_el_analista_guarda_los_atributos_y_quedan_en_el_historial(self):
        rf1 = Requisito.objects.get(codigo='RF-001')
        self.guardar('RF-002', justificacion='El paciente necesita constancia de la cita.', riesgo='medio',
                     dificultad='baja', dependencias=[rf1.pk])
        rf2 = Requisito.objects.get(codigo='RF-002')
        self.assertEqual((rf2.justificacion, rf2.riesgo, rf2.dificultad),
                         ('El paciente necesita constancia de la cita.', 'medio', 'baja'))
        self.assertEqual(list(rf2.dependencias.all()), [rf1])
        self.assertEqual(list(rf1.dependientes.all()), [rf2])
        ultima = rf2.versiones.order_by('-numero').first().datos
        self.assertEqual((ultima['riesgo'], ultima['dificultad'], ultima['dependencias']), ('Medio', 'Baja', 'RF-001'))
        # Quien solo consulta los ve en solo lectura
        self.client.force_login(self.revisor)
        detalle = self.client.get(self.url('RF-002', 'detalle'))
        self.assertContains(detalle, 'El paciente necesita constancia de la cita.')
        self.assertContains(detalle, reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))

    def test_no_depende_de_si_mismo_ni_de_otro_proyecto(self):
        from apps.proyectos.models import Cliente, Proyecto
        otro = Proyecto.objects.create(codigo='PRY-002', nombre='Otro', cliente=Cliente.objects.create(nombre='X'),
                                       creado_por=self.analista)
        ajeno = Requisito.objects.create(proyecto=otro, codigo='RF-001', tipo='funcional')
        rf2 = Requisito.objects.get(codigo='RF-002', proyecto=self.proyecto)
        for invalido in (rf2.pk, ajeno.pk):
            self.guardar('RF-002', dependencias=[invalido])
            self.assertFalse(rf2.dependencias.exists())

    def test_sin_completar_no_se_crean_versiones_vacias(self):
        from . import historial
        rf1 = Requisito.objects.get(codigo='RF-001')
        historial.capturar(rf1, self.analista, 'prueba', 'primera foto')
        antes = rf1.versiones.count()
        self.assertIsNone(historial.capturar(rf1, self.analista, 'prueba', 'sin cambios'))
        self.assertEqual(rf1.versiones.count(), antes)
        self.assertNotIn('riesgo', historial.foto(rf1))  # vacíos: no entran en la foto

    def test_salen_en_la_ficha_del_srs_solo_si_estan_completos(self):
        from apps.catalogos.models import SeccionSrs
        from apps.documentos import srs
        rf1 = Requisito.objects.get(codigo='RF-001')
        self.guardar('RF-002', justificacion='Constancia para el paciente.', riesgo='alto', dependencias=[rf1.pk])
        doc = srs.armar(self.proyecto, list(SeccionSrs.objects.filter(numero=3)))
        fichas = {b.codigo: dict(b.atributos) for s in doc.secciones for b in s.bloques if b.tipo == 'requisito'}
        self.assertEqual(fichas['RF-002']['Justificación'], 'Constancia para el paciente.')
        self.assertEqual((fichas['RF-002']['Riesgo'], fichas['RF-002']['Depende de']), ('Alto', 'RF-001'))
        self.assertNotIn('Dificultad', fichas['RF-002'])
        self.assertNotIn('Justificación', fichas['RF-001'])

    @mock.patch('apps.nlp.proveedores.sugerir_organizacion')
    def test_sugerir_con_claude_rellena_los_atributos_iso(self, sugerir):
        sugerir.return_value = {
            'modulo': 'Notificaciones', 'prioridad': 'should', 'justificacion': 'Dijo «debería».',
            'razon': 'El paciente necesita constancia de su cita.', 'riesgo': 'medio',
            'motivo_riesgo': 'Afecta la asistencia.', 'dificultad': 'baja', 'motivo_dificultad': 'Correo simple.',
            'dependencias': ['RF-001', 'RF-999'], 'motivo_dependencias': 'Primero hay que agendar.'}
        for codigo in ('RF-001', 'RF-002'):
            self.client.post(self.url(codigo), {'accion': 'aceptar'})
        self.client.post(self.url('RF-002', 'sugerir_organizacion'))
        _, kwargs = sugerir.call_args
        candidatos = [c for c, _ in kwargs['otros_requisitos']]
        self.assertIn('RF-001', candidatos)        # los demás requisitos validados del proyecto
        self.assertNotIn('RF-002', candidatos)     # nunca él mismo
        self.assertNotIn('RNF-001', candidatos)    # sin enunciado validado todavía
        respuesta = self.client.get(self.url('RF-002', 'detalle'))
        form = respuesta.context['form_atributos']
        self.assertEqual(form['justificacion'].value(), 'El paciente necesita constancia de su cita.')
        self.assertEqual((form['riesgo'].value(), form['dificultad'].value()), ('medio', 'baja'))
        marcadas = [f['requisito'].codigo for f in form.filas_dependencias if f['marcado']]
        self.assertEqual(marcadas, ['RF-001'])  # RF-999 no existe: se descarta
        self.assertContains(respuesta, 'Primero hay que agendar.')
        self.assertFalse(Requisito.objects.get(codigo='RF-002').dependencias.exists())  # aún no se guarda


class ProponerValoresTests(BaseRequisitos):
    """«Proponer valores»: la IA sugiere, el analista confirma o cambia cada valor."""

    def setUp(self):
        super().setUp()
        self.client.post(self.url('RNF-001'), {'accion': 'editar', 'texto':
                         'El sistema deberá responder en [N] segundos para el [P] % de las solicitudes.'})
        self.rnf = Requisito.objects.get(codigo='RNF-001')
        self.rnf.criterios.create(orden=1, dado='hay [N] usuarios', cuando='se consulta', entonces='responde')

    def proponer(self, valores, **datos):
        with mock.patch('apps.nlp.claude.disponible', return_value=True),              mock.patch('apps.nlp.claude.proponer_valores', return_value=valores) as llamada:
            self.client.post(self.url('RNF-001', 'proponer_valores'), datos)
        return llamada

    def detalle(self):
        return self.client.get(self.url('RNF-001', 'detalle')).context

    def test_enunciado_propone_aplica_y_registra_quien_decidio(self):
        llamada = self.proponer([('2', 'Práctica común.'), ('95', 'Percentil habitual.')], ambito='enunciado')
        self.assertEqual([m for _, m, _ in llamada.call_args.args[2]], ['[N]', '[P]'])  # solo el enunciado
        self.assertEqual(self.rnf.enunciado_final.count('['), 2)        # todavía no se cambia nada
        self.client.post(self.url('RNF-001', 'proponer_valores'), {'accion': 'aplicar', 'valor_0': '2', 'valor_1': '99'})
        self.rnf.refresh_from_db()
        self.assertEqual(self.rnf.enunciado_final,
                         'El sistema deberá responder en 2 segundos para el 99 % de las solicitudes.')
        self.assertEqual(self.rnf.criterios.get().dado, 'hay [N] usuarios')   # los criterios no se tocan
        historial = self.rnf.actividades.first().descripcion
        self.assertIn('1 propuesto por', historial)
        self.assertIn('1 escrito por el analista', historial)

    def test_criterios_guardados(self):
        llamada = self.proponer([('50', 'Carga típica.')], ambito='criterios')
        self.assertEqual([e for e, _, _ in llamada.call_args.args[2]], ['Criterio 1 · Dado'])
        self.assertEqual(self.detalle()['valores_propuestos']['ambito'], 'criterios')
        self.client.post(self.url('RNF-001', 'proponer_valores'), {'accion': 'aplicar', 'valor_0': '50'})
        self.assertEqual(self.rnf.criterios.get().dado, 'hay 50 usuarios')
        self.assertFalse(self.detalle()['marcadores_criterios'])

    def test_criterios_sugeridos_sin_agregar(self):
        sesion = self.client.session
        sesion[f'criterios_sugeridos_{self.rnf.pk}'] = {'modelo': 'Claude', 'lista': [
            {'dado': 'hay [N] socios conectados', 'cuando': 'se consulta', 'entonces': 'responde en [T] s'}, None]}
        sesion.save()
        self.proponer([('100', 'Carga de un gimnasio mediano.'), ('2', 'Igual al requisito.')], ambito='sugeridos')
        sugeridos = self.detalle()['criterios_sugeridos']
        _, criterio, notas = sugeridos['lista'][0]
        self.assertEqual((criterio['dado'], criterio['entonces']), ('hay 100 socios conectados', 'responde en 2 s'))
        self.assertEqual(notas[0], '[N] → 100: Carga de un gimnasio mediano.')
        self.assertFalse(sugeridos['con_marcadores'])
        self.assertEqual(self.rnf.criterios.count(), 1)                 # sigue sin agregarse nada

    def test_si_el_texto_cambio_no_aplica(self):
        self.proponer([('2', 'a'), ('95', 'b')], ambito='enunciado')
        Requisito.objects.filter(pk=self.rnf.pk).update(enunciado_final='El sistema deberá responder en [N] s.')
        self.client.post(self.url('RNF-001', 'proponer_valores'), {'accion': 'aplicar', 'valor_0': '2'})
        self.rnf.refresh_from_db()
        self.assertEqual(self.rnf.enunciado_final, 'El sistema deberá responder en [N] s.')

    def test_sugerir_con_ia_trae_los_valores_propuestos(self):
        from types import SimpleNamespace
        criterio = SimpleNamespace(dado='hay [N] usuarios conectados', cuando='se consulta', entonces='responde en [T] s')
        with mock.patch('apps.nlp.claude.disponible', return_value=True), \
                mock.patch('apps.nlp.claude.proponer_criterios', return_value=[criterio]), \
                mock.patch('apps.nlp.claude.proponer_valores',
                           return_value=[('50', 'Carga típica.'), ('2', 'Igual al requisito.')]):
            self.client.post(self.url('RNF-001', 'sugerir_criterios'))
        sugeridos = self.detalle()['criterios_sugeridos']
        _, propuesta, notas = sugeridos['lista'][0]
        self.assertEqual((propuesta['dado'], propuesta['entonces']), ('hay 50 usuarios conectados', 'responde en 2 s'))
        self.assertEqual(notas[0], '[N] → 50: Carga típica.')
        self.assertFalse(sugeridos['con_marcadores'])
        self.assertTrue(sugeridos['valores_de'])
        self.assertEqual(self.rnf.criterios.count(), 1)                 # nada se agrega solo

    @mock.patch('apps.nlp.claude.disponible', return_value=False)
    def test_sin_ia_muestra_los_campos_vacios(self, _):
        self.client.post(self.url('RNF-001', 'proponer_valores'), {'ambito': 'enunciado'})
        self.assertEqual([v['valor'] for v in self.detalle()['valores_propuestos']['items']], ['', ''])


class EdicionSinCambiosTests(BaseRequisitos):
    """Guardar edición con el mismo texto no cuenta como cambio."""

    def test_mismo_texto_no_registra_cambio(self):
        from apps.core.models import RegistroActividad
        self.client.post(self.url('RNF-001'), {'accion': 'aceptar'})
        rnf = Requisito.objects.get(codigo='RNF-001')
        respuesta = self.client.post(self.url('RNF-001'), {'accion': 'editar', 'texto': rnf.enunciado_final,
                                                           'patron': rnf.patron_ears_id}, follow=True)
        self.assertContains(respuesta, 'No hubo cambios')
        self.assertFalse(RegistroActividad.objects.filter(accion='editar_ears').exists())

    def test_cambiar_solo_el_patron_si_cuenta(self):
        self.client.post(self.url('RNF-001'), {'accion': 'aceptar'})
        rnf = Requisito.objects.get(codigo='RNF-001')
        evento = PatronEars.objects.get(nombre='Dirigido por evento')
        self.client.post(self.url('RNF-001'), {'accion': 'editar', 'texto': rnf.enunciado_final, 'patron': evento.pk})
        self.assertEqual(Requisito.objects.get(codigo='RNF-001').patron_ears, evento)


class FiltroListaTests(BaseRequisitos):

    def test_busqueda_sin_distinguir_tildes(self):
        Requisito.objects.filter(codigo='RF-001').update(enunciado_final='El sistema deberá enviar la notificación.')
        url = reverse('requisitos:lista', args=[self.proyecto.pk])
        codigos = lambda q: [r.codigo for r in self.client.get(url, {'q': q}).context['requisitos']]  # noqa: E731
        self.assertEqual(codigos('NOTIFICACION'), ['RF-001'])
        self.assertEqual(codigos('debera enviar'), ['RF-001'])
