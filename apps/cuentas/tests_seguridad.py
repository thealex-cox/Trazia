"""
Pruebas de la seguridad del inicio de sesión: bloqueo por intentos fallidos y cierre por inactividad.

Ejecutar:  python manage.py test apps.cuentas.tests_seguridad
"""

import time
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import RegistroActividad
from apps.proyectos.tests import crear_usuario

from . import sesion
from .models import IntentoIngreso
from .roles import ADMINISTRADOR, ANALISTA

CLAVE = 'Analista2026!x'


class BloqueoTests(TestCase):

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.usuario = crear_usuario('analista', ANALISTA, 'Daniela')
        self.usuario.email = 'dtorres@trazia.ec'
        self.usuario.set_password(CLAVE)
        self.usuario.save()

    def entrar(self, clave, usuario='analista', ip='127.0.0.1'):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse('cuentas:login'), {'username': usuario, 'password': clave},
                                    REMOTE_ADDR=ip)

    def error(self, respuesta):
        return ' '.join(respuesta.context['form'].non_field_errors()) if respuesta.context else ''

    def test_cinco_fallos_bloquean_la_cuenta_aunque_luego_acierte(self):
        for _ in range(2):
            self.assertNotIn('Te qued', self.error(self.entrar('mala')))  # los primeros fallos no avisan
        self.assertIn('Te quedan 2 intentos', self.error(self.entrar('mala')))
        self.assertIn('Te queda 1 intento', self.error(self.entrar('mala')))
        self.assertIn('Bloqueamos el ingreso', self.error(self.entrar('mala')))
        respuesta = self.entrar(CLAVE)  # la contraseña correcta tampoco entra durante el bloqueo
        self.assertIn('Demasiados intentos fallidos', self.error(respuesta))
        self.assertNotIn('_auth_user_id', self.client.session)
        # Aviso al dueño y auditoría
        aviso, = mail.outbox
        self.assertEqual(aviso.to, ['dtorres@trazia.ec'])
        self.assertIn('Bloqueamos el ingreso', aviso.subject)
        self.assertEqual(RegistroActividad.objects.filter(accion='bloqueo_ingreso').count(), 1)

    def test_usuario_y_correo_cuentan_juntos(self):
        for i in range(5):
            self.entrar('mala', usuario='analista' if i % 2 else 'DTorres@trazia.ec')
        self.assertIn('Demasiados intentos', self.error(self.entrar(CLAVE)))

    def test_el_bloqueo_vence_y_entrar_bien_borra_los_intentos(self):
        for _ in range(5):
            self.entrar('mala')
        IntentoIngreso.objects.update(creado_en=timezone.now() - timedelta(minutes=16))
        respuesta = self.entrar(CLAVE)
        self.assertRedirects(respuesta, reverse('core:dashboard'), fetch_redirect_response=False)
        self.assertFalse(IntentoIngreso.objects.filter(cuenta=f'u:{self.usuario.pk}').exists())

    def test_tres_fallos_y_un_acierto_reinician_la_cuenta(self):
        for _ in range(3):
            self.entrar('mala')
        self.entrar(CLAVE)
        self.client.logout()
        for _ in range(3):
            self.entrar('mala')
        self.assertNotIn('Demasiados', self.error(self.entrar('mala')))

    @override_settings(BLOQUEO_INTENTOS_IP=4)
    def test_muchos_fallos_desde_una_ip_la_bloquean(self):
        for i in range(4):
            self.entrar('mala', usuario=f'inventado{i}', ip='10.0.0.9')
        self.assertIn('Demasiados intentos', self.error(self.entrar(CLAVE, ip='10.0.0.9')))
        respuesta = self.entrar(CLAVE, ip='10.0.0.10')  # desde otra dirección sí entra
        self.assertEqual(respuesta.status_code, 302)

    def test_el_administrador_desbloquea(self):
        for _ in range(5):
            self.entrar('mala')
        admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        self.client.force_login(admin)
        lista = self.client.get(reverse('cuentas:usuarios'))
        self.assertContains(lista, 'Bloqueada')
        self.client.post(reverse('cuentas:desbloquear', args=[self.usuario.pk]))
        self.assertTrue(RegistroActividad.objects.filter(accion='desbloquear_cuenta').exists())
        self.client.logout()
        self.assertEqual(self.entrar(CLAVE).status_code, 302)


class InactividadTests(TestCase):

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.usuario = crear_usuario('analista', ANALISTA, 'Daniela')
        self.usuario.set_password(CLAVE)
        self.usuario.save()

    def entrar(self, recordar):
        datos = {'username': 'analista', 'password': CLAVE}
        if recordar:
            datos['recordar'] = 'on'
        self.client.post(reverse('cuentas:login'), datos)

    def inactivo(self, segundos):
        s = self.client.session
        s[sesion.ULTIMA] = time.time() - segundos
        s.save()

    def test_sin_recordar_se_cierra_a_los_30_minutos(self):
        self.entrar(recordar=False)
        self.inactivo(29 * 60)
        self.assertEqual(self.client.get(reverse('cuentas:perfil')).status_code, 200)
        self.inactivo(31 * 60)
        respuesta = self.client.get(reverse('cuentas:perfil'))
        self.assertRedirects(respuesta, f"{reverse('cuentas:login')}?inactividad=1&next=%2Fcuentas%2Fperfil%2F",
                             fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertTrue(RegistroActividad.objects.filter(descripcion='Su sesión se cerró por inactividad').exists())
        self.assertContains(self.client.get(respuesta.url), 'Tu sesión se cerró por inactividad')

    def test_con_recordar_aguanta_mas(self):
        self.entrar(recordar=True)
        self.inactivo(2 * 3600)
        self.assertEqual(self.client.get(reverse('cuentas:perfil')).status_code, 200)
        self.inactivo(9 * 3600)
        self.assertEqual(self.client.get(reverse('cuentas:perfil')).status_code, 302)

    def test_consultar_el_estado_no_renueva_y_seguir_conectado_si(self):
        self.entrar(recordar=False)
        self.inactivo(25 * 60)
        estado = self.client.get(reverse('cuentas:sesion_estado')).json()
        self.assertTrue(estado['activa'])
        self.assertLess(estado['restante'], 6 * 60)
        self.assertLess(self.client.get(reverse('cuentas:sesion_estado')).json()['restante'], 6 * 60)
        renovada = self.client.post(reverse('cuentas:sesion_renovar')).json()
        self.assertGreater(renovada['restante'], 29 * 60)

    def test_la_consulta_de_una_sesion_vencida_responde_json(self):
        self.entrar(recordar=False)
        self.inactivo(31 * 60)
        respuesta = self.client.get(reverse('cuentas:sesion_estado'), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual((respuesta.status_code, respuesta.json()['activa']), (401, False))

    def test_las_paginas_llevan_el_reloj_de_la_sesion(self):
        self.entrar(recordar=False)
        pagina = self.client.get(reverse('cuentas:perfil'))
        self.assertContains(pagina, 'data-sesion-estado=')
        self.assertContains(pagina, 'data-sesion-restante="')
