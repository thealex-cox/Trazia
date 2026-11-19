"""
Pruebas del historial de cambios de los requisitos (VersionRequisito).

Ejecutar:  python manage.py test apps.requisitos.tests_historial
"""

from django.urls import reverse

from apps.revision import flujo

from . import historial
from .models import Requisito, VersionRequisito
from .tests import BaseRequisitos


class HistorialTests(BaseRequisitos):

    def r(self, codigo='RF-001'):
        return Requisito.objects.get(codigo=codigo)

    def versiones(self, codigo='RF-001'):
        return list(self.r(codigo).versiones.order_by('numero'))

    def test_el_pipeline_deja_la_primera_version(self):
        primera, = self.versiones()
        self.assertEqual((primera.numero, primera.accion, primera.autor), (1, 'extraer_requisito', self.analista))
        self.assertEqual(primera.datos['estado_valor'], 'borrador')

    def test_cada_cambio_crea_una_version_con_lo_que_cambio(self):
        self.client.post(self.url('RF-001'), {'accion': 'aceptar'})
        enunciado = self.r().enunciado_final
        self.client.post(self.url('RF-001'), {'accion': 'editar', 'texto': enunciado + ' en menos de un minuto'})
        v1, v2, v3 = self.versiones()
        self.assertEqual((v2.accion, v3.accion), ('aceptar_ears', 'editar_ears'))
        cambios = {c['campo']: c for c in historial.comparar(v2.datos, v3.datos)}
        self.assertEqual(list(cambios), ['enunciado'])
        self.assertIn('<ins>', cambios['enunciado']['resaltado'])
        self.assertIn('minuto', cambios['enunciado']['resaltado'])

    def test_no_duplica_versiones_si_nada_cambio(self):
        self.client.post(self.url('RF-001'), {'accion': 'aceptar'})
        antes = VersionRequisito.objects.count()
        historial.capturar(self.r(), self.analista, 'prueba', 'Sin cambios')
        self.assertEqual(VersionRequisito.objects.count(), antes)

    def test_registra_criterios_estado_y_ronda(self):
        self.preparar()  # aceptar EARS, organizar (módulo, prioridad y criterio), completar RNF-001
        fase5 = [v for v in self.versiones() if v.accion == 'organizar_requisitos']
        self.assertTrue(fase5)
        self.assertIn('módulo', fase5[0].motivo)
        criterios = historial.comparar(self.versiones()[-2].datos, fase5[0].datos)
        self.assertIn('criterios', [c['campo'] for c in criterios])
        self.enviar_todos()
        ultima = self.versiones()[-1]
        self.assertEqual((ultima.accion, ultima.datos['estado_valor'], ultima.ronda_revision),
                         ('enviar_revision', 'en_revision', 1))

    def test_aprobacion_con_una_sola_funcion_queda_en_el_historial(self):
        self.preparar()
        self.enviar_todos()
        flujo.aprobar(self.r(), self.revisor)
        self.assertEqual(self.versiones()[-1].datos['estado_valor'], 'aprobado')

    def test_pagina_de_historial_y_comparacion(self):
        self.client.post(self.url('RF-001'), {'accion': 'aceptar'})
        url = reverse('requisitos:historial', args=[self.proyecto.pk, 'RF-001'])
        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'Historial de cambios de')
        self.assertEqual([v.numero for v in respuesta.context['versiones']], [2, 1])
        respuesta = self.client.get(url, {'desde': 1, 'hasta': 2})
        self.assertEqual([c['campo'] for c in respuesta.context['comparacion']['cambios']][0], 'enunciado')
        self.assertContains(respuesta, 'Diferencias entre')
        self.assertIsNone(self.client.get(url, {'desde': 1, 'hasta': 99}).context['comparacion'])
        detalle = self.client.get(reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))
        self.assertContains(detalle, 'Ver qué cambió en cada versión (2)')

    def test_el_texto_del_historial_se_escapa(self):
        resaltado = historial.resaltar_cambios('hola', 'hola <script>x</script>')
        self.assertNotIn('<script>', resaltado)
        self.assertIn('&lt;script&gt;', resaltado)
