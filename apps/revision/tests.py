"""
Pruebas de la Parte 7: flujo de revisión (enviar, aprobar, observar, reenviar).

Ejecutar:  python manage.py test apps.revision
"""

from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.catalogos.models import FuncionRevision, SubcaracteristicaCalidad
from apps.core.models import RegistroActividad
from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import ADMINISTRADOR, ANALISTA, REVISOR
from apps.proyectos.models import Proyecto, ProyectoMiembro, RolMiembro
from apps.proyectos.tests import crear_usuario
from apps.requisitos.models import Requisito
from apps.requisitos.tests import BaseRequisitos

from . import flujo
from .models import DecisionDictamen, EstadoObservacion


class FlujoRevisionTests(BaseRequisitos):
    """Parte de un proyecto con RF-001, RF-002 y RNF-001 recién generados por el pipeline."""

    def r(self, codigo):
        return Requisito.objects.get(codigo=codigo)

    def como_revisor(self):
        self.client.force_login(self.revisor)

    # --- Controles antes de enviar ---

    def test_no_se_envia_sin_validar_ni_organizar(self):
        problemas = flujo.problemas_para_enviar(self.r('RF-001'))
        self.assertIn('Falta validar el enunciado EARS.', problemas)
        self.assertIn('Necesita al menos un criterio de aceptación.', problemas)

    def test_no_se_envia_con_marcadores(self):
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.client.post(self.url(codigo), {'accion': 'aceptar'})
        self.client.post(reverse('proyectos:organizar', args=[self.proyecto.pk]))
        self.enviar_todos()
        self.assertEqual(self.r('RNF-001').estado, EstadoFlujo.BORRADOR)       # tiene [N] segundos
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.EN_REVISION)

    # --- Ciclo completo ---

    def test_enviar_actualiza_requisitos_y_proyecto(self):
        self.preparar()
        self.enviar_todos()
        self.assertEqual(set(Requisito.objects.values_list('estado', flat=True)), {EstadoFlujo.EN_REVISION})
        self.assertEqual(Proyecto.objects.get().estado, EstadoFlujo.EN_REVISION)

    def test_ciclo_observar_corregir_reenviar_aprobar(self):
        self.preparar()
        self.enviar_todos()

        self.como_revisor()
        bandeja = self.client.get(reverse('revision:bandeja'))
        self.assertEqual(len(bandeja.context['requisitos']), 3)
        self.assertEqual(bandeja.context['pendientes_revision'], 3)  # insignia del menú
        detalle = self.client.get(reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-002']))
        self.assertContains(detalle, 'Este requisito espera tu revisión')
        self.client.post(reverse('revision:observar', args=[self.proyecto.pk, 'RF-002']),
                         {'categoria': 'incompletitud', 'texto': 'Indica qué datos lleva el correo.'})
        self.assertEqual(self.r('RF-002').estado, EstadoFlujo.OBSERVADO)
        self.assertEqual(Proyecto.objects.get().estado, EstadoFlujo.OBSERVADO)

        # El analista corrige; no puede reenviar hasta resolver la observación
        self.client.force_login(self.analista)
        texto = 'Cuando el paciente agende, el sistema deberá enviar un correo con fecha, hora y médico.'
        self.client.post(self.url('RF-002'), {'accion': 'editar', 'texto': texto})
        detalle = self.client.get(reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-002']))
        self.assertIn('Tiene observaciones abiertas: resuélvelas antes de reenviar.', detalle.context['problemas_envio'])
        self.client.post(reverse('revision:enviar', args=[self.proyecto.pk, 'RF-002']))
        self.assertEqual(self.r('RF-002').estado, EstadoFlujo.OBSERVADO)
        observacion = self.r('RF-002').observaciones.get()
        self.client.post(reverse('revision:resolver_observacion', args=[self.proyecto.pk, 'RF-002', observacion.pk]))
        self.client.post(reverse('revision:enviar', args=[self.proyecto.pk, 'RF-002']))
        self.assertEqual(self.r('RF-002').estado, EstadoFlujo.EN_REVISION)

        # El revisor aprueba todo y el proyecto queda aprobado
        self.como_revisor()
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, codigo]))
        self.assertEqual(Proyecto.objects.get().estado, EstadoFlujo.APROBADO)
        decisiones = list(self.r('RF-002').dictamenes.order_by('creado_en').values_list('decision', flat=True))
        self.assertEqual(decisiones, [DecisionDictamen.OBSERVADO, DecisionDictamen.APROBADO])
        self.assertEqual(observacion.__class__.objects.get(pk=observacion.pk).estado, EstadoObservacion.RESUELTA)

    def test_aprobado_queda_bloqueado(self):
        self.preparar()
        self.enviar_todos()
        self.como_revisor()
        self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001']))
        self.client.force_login(self.analista)
        self.client.post(self.url('RF-001'), {'accion': 'editar', 'texto': 'El sistema deberá hacer otra cosa distinta.'})
        self.assertEqual(self.r('RF-001').enunciado_final, 'El sistema deberá permitir al paciente registrar la cita.')

    # --- Permisos y transiciones inválidas ---

    def test_no_se_aprueba_lo_que_no_esta_en_revision(self):
        self.como_revisor()
        self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001']))
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.BORRADOR)

    def test_observacion_requiere_texto(self):
        self.preparar()
        self.enviar_todos()
        self.como_revisor()
        self.client.post(reverse('revision:observar', args=[self.proyecto.pk, 'RF-001']),
                         {'categoria': 'otro', 'texto': 'mal'})
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.EN_REVISION)

    def test_analista_no_aprueba_y_revisor_no_envia(self):
        self.preparar()
        self.assertEqual(self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001'])).status_code, 403)
        self.como_revisor()
        self.assertEqual(self.enviar_todos().status_code, 403)

    def test_revisor_ajeno_no_ve_el_proyecto(self):
        self.preparar()
        self.enviar_todos()
        otro = crear_usuario('otro', 'Revisor / Interesado')
        self.client.force_login(otro)
        self.assertEqual(len(self.client.get(reverse('revision:bandeja')).context['requisitos']), 0)
        respuesta = self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001']))
        self.assertEqual(respuesta.status_code, 404)

    def test_administrador_ve_la_bandeja_en_solo_lectura(self):
        """Separación de funciones: el administrador supervisa, pero no aprueba ni observa."""
        self.preparar()
        self.enviar_todos()
        self.client.force_login(crear_usuario('jefe', ADMINISTRADOR))

        bandeja = self.client.get(reverse('revision:bandeja'))
        self.assertEqual(bandeja.status_code, 200)
        self.assertContains(bandeja, 'RF-001')
        self.assertNotContains(bandeja, reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001']))

        aprobar = self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001']))
        observar = self.client.post(reverse('revision:observar', args=[self.proyecto.pk, 'RF-001']),
                                    {'categoria': 'redaccion', 'texto': 'Debe precisar el tiempo.'})
        self.assertEqual(aprobar.status_code, 403)
        self.assertEqual(observar.status_code, 403)
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.EN_REVISION)

    def test_revisor_general_aprueba_sin_lista_de_verificacion(self):
        """Compatibilidad: un único revisor sin función aprueba solo, como antes."""
        self.preparar()
        self.enviar_todos()
        self.como_revisor()
        self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001']))
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.APROBADO)
        dictamen = self.r('RF-001').dictamenes.get()
        self.assertEqual((dictamen.funcion_revision, dictamen.ronda, dictamen.verificacion), (None, 1, []))

    def test_administrador_no_edita_ni_genera_srs(self):
        self.preparar()
        self.client.force_login(crear_usuario('jefe', ADMINISTRADOR))
        for url in (reverse('proyectos:ingesta', args=[self.proyecto.pk]),
                    reverse('proyectos:pipeline', args=[self.proyecto.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse('revision:enviar_listos', args=[self.proyecto.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('documentos:srs', args=[self.proyecto.pk])).status_code, 200)


class ConfirmarEnvioTests(BaseRequisitos):
    """Antes de enviar a revisión se pide confirmación, porque el requisito queda bloqueado."""

    def test_enviar_pide_confirmacion_y_avisa_el_bloqueo(self):
        self.preparar()
        lista = self.client.get(reverse('requisitos:lista', args=[self.proyecto.pk]))
        self.assertContains(lista, '¿Enviar 3 requisitos a revisión?')
        self.assertContains(lista, 'quedarán bloqueados')
        detalle = self.client.get(reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))
        self.assertContains(detalle, '¿Enviar RF-001 a revisión?')
        self.assertContains(detalle, 'RF-001 quedará bloqueado')
        respuesta = self.client.post(reverse('revision:enviar', args=[self.proyecto.pk, 'RF-001']), follow=True)
        self.assertContains(respuesta, 'Queda bloqueado para edición')
        # Ya en revisión, el botón (y su confirmación) desaparece
        self.assertNotContains(respuesta, '¿Enviar RF-001 a revisión?')


class RevisionPorFuncionesTests(BaseRequisitos):
    """
    Tres revisores con función: Negocio (el revisor de la base), Técnica y
    Calidad (QA). RF-001 y RF-002 son funcionales; RNF-001 es de rendimiento.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.negocio, cls.tecnica, cls.calidad, cls.seguridad = (
            FuncionRevision.objects.get(nombre=n) for n in ('Negocio', 'Técnica', 'Calidad (QA)', 'Seguridad'))
        cls.proyecto.proyectomiembro_set.filter(usuario=cls.revisor).update(funcion_revision=cls.negocio)
        cls.revisor_tec = crear_usuario('tecnico', REVISOR, 'Jorge')
        cls.revisor_qa = crear_usuario('qa', REVISOR, 'Lucía')
        for usuario, funcion in ((cls.revisor_tec, cls.tecnica), (cls.revisor_qa, cls.calidad)):
            ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=usuario,
                                           rol_en_proyecto=RolMiembro.REVISOR, funcion_revision=funcion)

    def r(self, codigo):
        return Requisito.objects.get(codigo=codigo)

    def en_revision(self):
        self.preparar()
        self.enviar_todos()

    def aprobar(self, usuario, codigo, todos=True):
        """Aprueba como `usuario`, confirmando (o no) toda su lista de verificación."""
        self.client.force_login(usuario)
        fila = flujo.fila_del_revisor(self.r(codigo), usuario)
        verificados = list(range(len(fila['items']))) if fila and todos else []
        return self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, codigo]),
                                {'verificado': verificados}, follow=True)

    def nombres(self, codigo):
        return [f['nombre'] for f in flujo.estado_revision(self.r(codigo))]

    # --- Catálogo ---

    def test_catalogo_trae_cuatro_funciones_con_su_lista(self):
        self.assertEqual(list(FuncionRevision.objects.values_list('nombre', flat=True)),
                         ['Negocio', 'Técnica', 'Calidad (QA)', 'Seguridad'])
        self.assertIn('Admite una sola interpretación (no ambiguo)', self.calidad.items())
        self.assertEqual(list(self.seguridad.caracteristicas.values_list('nombre', flat=True)), ['Seguridad'])

    # --- Quién revisa qué ---

    def test_cada_requisito_lo_revisan_las_funciones_que_le_corresponden(self):
        self.assertEqual(self.nombres('RF-001'), ['Negocio', 'Técnica', 'Calidad (QA)'])
        # Un revisor de Seguridad solo entra en los no funcionales de seguridad
        ProyectoMiembro.objects.create(proyecto=self.proyecto, usuario=crear_usuario('seg', REVISOR),
                                       rol_en_proyecto=RolMiembro.REVISOR, funcion_revision=self.seguridad)
        self.assertNotIn('Seguridad', self.nombres('RF-001'))
        self.assertNotIn('Seguridad', self.nombres('RNF-001'))      # rendimiento, no seguridad
        rnf = self.r('RNF-001')
        rnf.subcaracteristica_calidad = SubcaracteristicaCalidad.objects.get(nombre='Confidencialidad')
        rnf.save()
        self.assertIn('Seguridad', self.nombres('RNF-001'))

    def test_si_ninguna_funcion_cubre_el_requisito_cualquier_revisor_lo_aprueba(self):
        ProyectoMiembro.objects.filter(proyecto=self.proyecto, rol_en_proyecto=RolMiembro.REVISOR).delete()
        especialista = crear_usuario('seg', REVISOR)
        ProyectoMiembro.objects.create(proyecto=self.proyecto, usuario=especialista,
                                       rol_en_proyecto=RolMiembro.REVISOR, funcion_revision=self.seguridad)
        self.en_revision()
        self.assertEqual(self.nombres('RF-001'), ['Cualquier revisor'])
        self.aprobar(especialista, 'RF-001')
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.APROBADO)

    # --- Aprobación ---

    def test_queda_aprobado_solo_cuando_aprueban_todas_las_funciones(self):
        self.en_revision()
        respuesta = self.aprobar(self.revisor, 'RF-001')
        self.assertContains(respuesta, 'Falta: Técnica, Calidad (QA)')
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.EN_REVISION)
        self.aprobar(self.revisor_tec, 'RF-001')
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.EN_REVISION)
        self.aprobar(self.revisor_qa, 'RF-001')
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.APROBADO)
        funciones = set(self.r('RF-001').dictamenes.values_list('funcion_revision__nombre', flat=True))
        self.assertEqual(funciones, {'Negocio', 'Técnica', 'Calidad (QA)'})
        self.assertTrue(RegistroActividad.objects.filter(
            descripcion='RF-001 quedó aprobado por todas las funciones').exists())

    def test_para_aprobar_hay_que_confirmar_toda_la_lista(self):
        self.en_revision()
        respuesta = self.aprobar(self.revisor_qa, 'RF-001', todos=False)
        self.assertContains(respuesta, 'confirma todos los puntos de la lista de verificación de Calidad (QA)')
        self.assertFalse(self.r('RF-001').dictamenes.exists())
        self.aprobar(self.revisor_qa, 'RF-001')
        dictamen = self.r('RF-001').dictamenes.get()
        self.assertEqual(len(dictamen.verificacion), len(self.calidad.items()))
        self.assertTrue(all(v['cumple'] for v in dictamen.verificacion))

    def test_una_funcion_no_dictamina_dos_veces_ni_en_lugar_de_otra(self):
        self.en_revision()
        self.aprobar(self.revisor, 'RF-001')
        self.assertIsNone(flujo.fila_del_revisor(self.r('RF-001'), self.revisor))
        with self.assertRaises(flujo.TransicionInvalida):
            flujo.aprobar(self.r('RF-001'), self.revisor)
        self.assertEqual(self.r('RF-001').dictamenes.count(), 1)

    def test_dos_revisores_de_la_misma_funcion_basta_uno(self):
        otro = crear_usuario('tecnico2', REVISOR)
        ProyectoMiembro.objects.create(proyecto=self.proyecto, usuario=otro,
                                       rol_en_proyecto=RolMiembro.REVISOR, funcion_revision=self.tecnica)
        self.en_revision()
        self.aprobar(otro, 'RF-001')
        self.assertIsNone(flujo.fila_del_revisor(self.r('RF-001'), self.revisor_tec))

    # --- Bandeja ---

    def test_bandeja_muestra_a_cada_revisor_lo_que_espera_a_su_funcion(self):
        self.en_revision()
        self.aprobar(self.revisor, 'RF-001')
        self.client.force_login(self.revisor)
        bandeja = self.client.get(reverse('revision:bandeja'))
        self.assertEqual([r.codigo for r in bandeja.context['requisitos']], ['RF-002', 'RNF-001'])
        self.assertEqual(bandeja.context['en_otras_funciones'], 1)
        self.assertEqual(bandeja.context['pendientes_revision'], 2)
        self.assertContains(bandeja, 'Revisas como: Negocio')
        self.client.force_login(self.revisor_qa)
        bandeja = self.client.get(reverse('revision:bandeja'))
        self.assertEqual(len(bandeja.context['requisitos']), 3)
        self.assertContains(bandeja, 'Admite una sola interpretación')

    def bandeja(self, usuario, **filtros):
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse('revision:bandeja'), filtros)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def codigos(self, usuario, **filtros):
        return [r.codigo for r in self.bandeja(usuario, **filtros).context['requisitos']]

    def test_filtros_basicos_de_la_bandeja(self):
        self.en_revision()
        qa = self.revisor_qa
        self.assertEqual(self.codigos(qa, tipo='no_funcional'), ['RNF-001'])
        self.assertEqual(self.codigos(qa, tipo='funcional'), ['RF-001', 'RF-002'])
        self.assertEqual(self.codigos(qa, q='rf-002'), ['RF-002'])
        prioridad = self.r('RF-002').prioridad
        self.assertIn('RF-002', self.codigos(qa, prioridad=prioridad))
        self.assertEqual(self.codigos(qa, proyecto=self.proyecto.pk + 999), [])
        modulo = self.r('RF-001').modulo
        if modulo:
            self.assertIn('RF-001', self.codigos(qa, modulo=modulo.pk))
        # Valores inválidos se ignoran
        self.assertEqual(len(self.codigos(qa, tipo='x', prioridad='y', modulo='z', espera='w')), 3)

    def test_ver_todo_incluye_lo_que_espera_a_otras_funciones(self):
        self.en_revision()
        self.aprobar(self.revisor, 'RF-001')
        self.assertEqual(self.codigos(self.revisor), ['RF-002', 'RNF-001'])
        respuesta = self.bandeja(self.revisor, ver='todos')
        self.assertEqual([r.codigo for r in respuesta.context['requisitos']], ['RF-001', 'RF-002', 'RNF-001'])
        self.assertEqual((respuesta.context['mios'], respuesta.context['total_en_revision']), (2, 3))
        self.assertContains(respuesta, 'Solo lectura: no espera tu dictamen')

    def test_filtrar_por_funcion_que_falta_aprobar(self):
        self.en_revision()
        self.aprobar(self.revisor, 'RF-001')  # Negocio ya aprobó RF-001
        faltan_negocio = self.codigos(self.revisor_qa, funcion=self.negocio.pk)
        self.assertNotIn('RF-001', faltan_negocio)
        self.assertIn('RF-002', faltan_negocio)

    def test_filtrar_por_ronda_defectos_y_espera(self):
        from datetime import timedelta

        from django.utils import timezone
        self.en_revision()
        qa = self.revisor_qa
        self.assertEqual(len(self.codigos(qa, ronda='primera')), 3)
        self.assertEqual(self.codigos(qa, ronda='reenviados'), [])
        con = self.codigos(qa, defectos='con')
        sin = self.codigos(qa, defectos='sin')
        self.assertEqual(sorted(con + sin), ['RF-001', 'RF-002', 'RNF-001'])
        # RF-001 se envió hace 10 días
        RegistroActividad.objects.filter(accion='enviar_revision', requisito=self.r('RF-001')).update(
            creado_en=timezone.now() - timedelta(days=10))
        self.assertEqual(self.codigos(qa, espera=7), ['RF-001'])
        self.assertEqual(self.codigos(qa, orden='antiguos')[0], 'RF-001')
        self.assertEqual(self.codigos(qa, orden='recientes')[-1], 'RF-001')
        self.assertContains(self.bandeja(qa), 'Lleva más de una semana')

    def test_chips_y_limpiar_filtros_conservan_la_vista(self):
        self.en_revision()
        respuesta = self.bandeja(self.revisor_qa, tipo='funcional', q='RF', ver='todos', orden='antiguos')
        etiquetas = dict(respuesta.context['etiquetas'])
        self.assertIn('Funcional', etiquetas)
        self.assertNotIn('tipo=', etiquetas['Funcional'])
        self.assertIn('q=RF', etiquetas['Funcional'])
        self.assertEqual(respuesta.context['limpiar'], '?ver=todos&orden=antiguos')
        self.assertContains(respuesta, 'Limpiar filtros')
        vacia = self.bandeja(self.revisor_qa, q='no-existe-xyz')
        self.assertContains(vacia, 'Ningún requisito coincide con los filtros')

    # --- Observación y nueva ronda ---

    def test_observacion_de_una_funcion_devuelve_el_requisito_y_abre_otra_ronda(self):
        self.en_revision()
        self.aprobar(self.revisor, 'RF-002')
        self.client.force_login(self.revisor_qa)
        self.client.post(reverse('revision:observar', args=[self.proyecto.pk, 'RF-002']),
                         {'categoria': 'incompletitud', 'texto': 'Indica qué datos lleva el correo.',
                          'incumplido': ['3']})
        requisito = self.r('RF-002')
        self.assertEqual(requisito.estado, EstadoFlujo.OBSERVADO)
        observacion = requisito.observaciones.get()
        self.assertEqual(observacion.funcion_revision, self.calidad)
        dictamen = requisito.dictamenes.get(decision=DecisionDictamen.OBSERVADO)
        self.assertEqual(dictamen.incumplidos, ['No le falta información (completo)'])

        # El analista resuelve y reenvía: ronda 2, la aprobación de Negocio ya no cuenta
        self.client.force_login(self.analista)
        self.client.post(reverse('revision:resolver_observacion', args=[self.proyecto.pk, 'RF-002', observacion.pk]))
        self.client.post(reverse('revision:enviar', args=[self.proyecto.pk, 'RF-002']))
        requisito = self.r('RF-002')
        self.assertEqual((requisito.estado, requisito.ronda_revision), (EstadoFlujo.EN_REVISION, 2))
        self.assertFalse(any(f['dictamen'] for f in flujo.estado_revision(requisito)))
        self.assertIsNotNone(flujo.fila_del_revisor(requisito, self.revisor))

    # --- Equipo ---

    def test_quitar_al_revisor_que_faltaba_aprueba_lo_pendiente(self):
        self.en_revision()
        self.aprobar(self.revisor, 'RF-001')
        self.aprobar(self.revisor_tec, 'RF-001')
        self.client.force_login(self.analista)
        miembro = ProyectoMiembro.objects.get(proyecto=self.proyecto, usuario=self.revisor_qa)
        self.client.post(reverse('proyectos:quitar_miembro', args=[self.proyecto.pk, miembro.pk]))
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.APROBADO)
        self.assertEqual(self.r('RF-002').estado, EstadoFlujo.EN_REVISION)

    def test_agregar_revisor_con_funcion(self):
        self.client.force_login(self.analista)
        nuevo = crear_usuario('seg', REVISOR, 'Pablo')
        self.client.post(reverse('proyectos:agregar_miembro', args=[self.proyecto.pk]),
                         {'usuario': nuevo.pk, 'funcion_revision': self.seguridad.pk})
        miembro = ProyectoMiembro.objects.get(proyecto=self.proyecto, usuario=nuevo)
        self.assertEqual((miembro.rol_en_proyecto, miembro.funcion_revision), (RolMiembro.REVISOR, self.seguridad))
        detalle = self.client.get(reverse('proyectos:detalle', args=[self.proyecto.pk]))
        self.assertContains(detalle, 'Seguridad')

    def test_un_analista_no_recibe_funcion_de_revision(self):
        self.client.force_login(self.analista)
        otro = crear_usuario('analista2', ANALISTA)
        self.client.post(reverse('proyectos:agregar_miembro', args=[self.proyecto.pk]),
                         {'usuario': otro.pk, 'funcion_revision': self.calidad.pk})
        self.assertFalse(ProyectoMiembro.objects.filter(usuario=otro).exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProyectoMiembro.objects.create(proyecto=self.proyecto, usuario=otro,
                                           rol_en_proyecto=RolMiembro.ANALISTA, funcion_revision=self.calidad)

    def test_detalle_del_requisito_muestra_el_avance_por_funcion(self):
        self.en_revision()
        self.aprobar(self.revisor, 'RF-001')
        self.client.force_login(self.revisor_tec)
        detalle = self.client.get(reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))
        self.assertContains(detalle, 'Revisas como: Técnica')
        self.assertEqual([f['aprobada'] for f in detalle.context['funciones_revision']], [True, False, False])
