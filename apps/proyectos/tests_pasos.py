"""
Guía de «siguiente paso» del proyecto y páginas de error propias.

Ejecutar:  python manage.py test apps.proyectos.tests_pasos
"""
from django.urls import reverse

from apps.core.opciones import EstadoFlujo
from apps.requisitos.models import Requisito

from . import pasos
from .tests_pipeline import MINUTA, BasePipeline


def actual(proyecto):
    return pasos.guia(proyecto)['actual']


class GuiaPasosTests(BasePipeline):

    def test_avanza_por_cada_paso_del_flujo(self):
        self.assertEqual(actual(self.proyecto)['numero'], 1)            # sin textos
        fuente = self.fuente(MINUTA)
        self.assertEqual(actual(self.proyecto)['numero'], 2)            # texto sin procesar
        self.ejecutar(fuente)
        paso = actual(self.proyecto)
        self.assertEqual(paso['numero'], 3)                             # falta validar la redacción
        self.assertIn('quedan 3 requisitos', paso['texto'])
        self.assertEqual(paso['url'], reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))

        self.proyecto.requisitos.update(enunciado_final='El sistema deberá registrar citas.')
        self.assertEqual(actual(self.proyecto)['numero'], 4)            # validados, sin enviar
        self.proyecto.requisitos.update(estado=EstadoFlujo.EN_REVISION)
        self.assertEqual(actual(self.proyecto)['numero'], 5)            # esperando al revisor
        self.proyecto.requisitos.update(estado=EstadoFlujo.APROBADO)
        self.assertEqual(actual(self.proyecto)['numero'], 6)            # falta el SRS final

    def test_un_requisito_observado_vuelve_al_paso_de_envio(self):
        self.ejecutar(self.fuente(MINUTA))
        self.proyecto.requisitos.update(enunciado_final='El sistema deberá registrar citas.',
                                        estado=EstadoFlujo.APROBADO)
        Requisito.objects.filter(codigo='RF-001').update(estado=EstadoFlujo.OBSERVADO)
        paso = actual(self.proyecto)
        self.assertEqual(paso['numero'], 4)
        self.assertTrue(paso['url'].endswith('?estado=observado'))

    def test_el_detalle_muestra_la_guia_al_analista_y_no_al_revisor(self):
        url = reverse('proyectos:detalle', args=[self.proyecto.pk])
        self.assertContains(self.client.get(url), 'Siguiente paso')
        self.client.force_login(self.revisor)
        self.assertNotContains(self.client.get(url), 'Siguiente paso')


class PaginasErrorTests(BasePipeline):

    def test_404_propia_con_sesion_y_sin_sesion(self):
        respuesta = self.client.get('/no-existe/')
        self.assertEqual(respuesta.status_code, 404)
        self.assertContains(respuesta, 'No encontramos esta página', status_code=404)
        self.assertContains(respuesta, 'Ver proyectos', status_code=404)
        self.client.logout()
        respuesta = self.client.get('/no-existe/')
        self.assertContains(respuesta, 'Ir a la página de inicio', status_code=404)
