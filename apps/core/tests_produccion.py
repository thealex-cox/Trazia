"""
Pruebas de la configuración de producción y del chequeo de salud.

Ejecutar:  python manage.py test apps.core.tests_produccion
"""

import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

RAIZ = Path(settings.BASE_DIR)


def _manage(*argumentos, **entorno):
    """Ejecuta manage.py en otro proceso con las variables dadas (el .env no las pisa)."""
    env = {**os.environ, **entorno}
    return subprocess.run([sys.executable, 'manage.py', *argumentos], cwd=RAIZ, env=env,
                          capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)


class SaludTests(TestCase):

    def test_responde_sin_sesion(self):
        respuesta = self.client.get(reverse('core:salud'), HTTP_HOST='localhost')
        self.assertEqual((respuesta.status_code, respuesta.json()), (200, {'estado': 'ok'}))

    def test_sin_base_de_datos_responde_503_sin_detalles(self):
        with mock.patch('django.db.backends.base.base.BaseDatabaseWrapper.cursor', side_effect=Exception('caída')), \
                self.assertLogs('django.request', 'ERROR'):
            respuesta = self.client.get(reverse('core:salud'), HTTP_HOST='localhost')
        self.assertEqual(respuesta.status_code, 503)
        self.assertNotIn('caída', respuesta.content.decode())


class ConfiguracionProduccionTests(SimpleTestCase):
    CLAVE = 'k' * 20 + 'a-clave-de-prueba-larga-y-aleatoria-0123456789'

    def test_en_produccion_exige_una_secret_key_propia(self):
        resultado = _manage('check', DEBUG='False', SECRET_KEY='django-insecure-cambiar-en-produccion')
        self.assertNotEqual(resultado.returncode, 0)
        self.assertIn('SECRET_KEY propia', resultado.stderr)

    def test_check_deploy_sin_advertencias(self):
        resultado = _manage('check', '--deploy', '--fail-level', 'WARNING',
                            DEBUG='False', SECRET_KEY=self.CLAVE, ALLOWED_HOSTS='trazia.ejemplo.ec')
        self.assertEqual(resultado.returncode, 0, resultado.stderr + resultado.stdout)
