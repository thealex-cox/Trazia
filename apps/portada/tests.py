"""
Pruebas de la página de inicio pública y del mantenimiento del carrusel.

Ejecutar:  python manage.py test apps.portada
"""

import shutil
import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.cuentas.roles import ADMINISTRADOR, ANALISTA
from apps.proyectos.tests import crear_usuario

from .models import Diapositiva, PreguntaFrecuente

TEMPORAL = tempfile.mkdtemp()


def png():
    datos = BytesIO()
    Image.new('RGB', (16, 9), '#10a37f').save(datos, 'PNG')
    return SimpleUploadedFile('portada.png', datos.getvalue(), content_type='image/png')


@override_settings(MEDIA_ROOT=TEMPORAL)
class PortadaTests(TestCase):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMPORAL, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'

    def test_sin_sesion_se_ve_la_portada_y_con_sesion_el_panel(self):
        inicio = self.client.get(reverse('core:dashboard'))
        self.assertTemplateUsed(inicio, 'portada/inicio.html')
        self.assertContains(inicio, reverse('cuentas:registro'))
        self.assertContains(inicio, reverse('cuentas:login'))
        self.assertContains(inicio, Diapositiva.objects.first().titulo)          # contenido inicial
        self.assertContains(inicio, PreguntaFrecuente.objects.first().pregunta)
        self.client.force_login(self.analista)
        self.assertTemplateUsed(self.client.get(reverse('core:dashboard')), 'core/dashboard.html')

    def test_solo_diapositivas_activas_y_vigentes(self):
        hoy = timezone.localdate()
        Diapositiva.objects.update(activa=False)
        Diapositiva.objects.create(titulo='Aviso vencido', texto='x', hasta=hoy - timedelta(days=1))
        Diapositiva.objects.create(titulo='Aviso futuro', texto='x', desde=hoy + timedelta(days=1))
        Diapositiva.objects.create(titulo='Aviso de hoy', texto='x', desde=hoy, hasta=hoy)
        self.assertEqual([d.titulo for d in Diapositiva.visibles()], ['Aviso de hoy'])

    def test_el_administrador_sube_una_imagen_y_se_ve_en_la_portada(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse('catalogos:nuevo', args=['diapositiva']), {
            'titulo': 'Nueva', 'texto': 'Con imagen', 'imagen': png(), 'icono': 'bi-stars',
            'boton_texto': 'Ver', 'boton_enlace': '#funciones', 'orden': 0, 'activa': 'on'})
        self.assertRedirects(respuesta, reverse('catalogos:index') + '#portada', fetch_redirect_response=False)
        nueva = Diapositiva.objects.get(titulo='Nueva')
        self.assertTrue(nueva.imagen.name.startswith('portada/'))
        self.client.logout()
        url = reverse('portada:imagen', args=[nueva.pk])
        self.assertContains(self.client.get(reverse('core:dashboard')), f'src="{url}"')
        self.assertEqual(self.client.get(url).status_code, 200)
        nueva.activa = False
        nueva.save()
        self.assertEqual(self.client.get(url).status_code, 404)  # una inactiva no se publica

    def test_validaciones_de_la_diapositiva(self):
        self.client.force_login(self.admin)
        base = {'titulo': 'X', 'texto': 'Y', 'icono': 'bi-stars', 'orden': 0, 'activa': 'on'}
        respuesta = self.client.post(reverse('catalogos:nuevo', args=['diapositiva']),
                                     {**base, 'boton_texto': 'Ir', 'boton_enlace': 'javascript:alert(1)'})
        self.assertContains(respuesta, 'Usa una ruta de Trazia')
        respuesta = self.client.post(reverse('catalogos:nuevo', args=['diapositiva']), {**base, 'boton_texto': 'Ir'})
        self.assertContains(respuesta, 'El botón necesita texto y enlace')
        texto = SimpleUploadedFile('virus.exe', b'MZ', content_type='application/octet-stream')
        respuesta = self.client.post(reverse('catalogos:nuevo', args=['diapositiva']), {**base, 'imagen': texto})
        self.assertFalse(Diapositiva.objects.filter(titulo='X').exists())

    def test_solo_el_administrador_mantiene_la_portada(self):
        self.client.force_login(self.analista)
        self.assertEqual(self.client.get(reverse('catalogos:nuevo', args=['pregunta'])).status_code, 403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('catalogos:index')), 'data-bs-target="#portada"')
