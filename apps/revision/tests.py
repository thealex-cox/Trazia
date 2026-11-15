"""
Pruebas de la Parte 7: flujo de revisión (enviar, aprobar, observar, reenviar).

Ejecutar:  python manage.py test apps.revision
"""

from django.urls import reverse

from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import ADMINISTRADOR
from apps.proyectos.models import Proyecto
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
        self.assertContains(detalle, 'Aprobar requisito')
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

    def test_administrador_no_edita_ni_genera_srs(self):
        self.preparar()
        self.client.force_login(crear_usuario('jefe', ADMINISTRADOR))
        for url in (reverse('proyectos:ingesta', args=[self.proyecto.pk]),
                    reverse('proyectos:pipeline', args=[self.proyecto.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse('revision:enviar_listos', args=[self.proyecto.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('documentos:srs', args=[self.proyecto.pk])).status_code, 200)
