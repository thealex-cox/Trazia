"""
Pruebas del correo: recuperar la contraseña, avisos del flujo de revisión y de las solicitudes de cuenta.

Ejecutar:  python manage.py test apps.cuentas.tests_correo
"""

import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from apps.core import correo
from apps.core.models import RegistroActividad
from apps.proyectos.tests import crear_usuario
from apps.requisitos.tests import BaseRequisitos

from .models import EstadoSolicitud, SolicitudCuenta, perfil_de
from .roles import ADMINISTRADOR, ANALISTA

Usuario = get_user_model()


class RecuperarClaveTests(TestCase):

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.usuario = crear_usuario('analista', ANALISTA, 'Daniela')
        self.usuario.email = 'dtorres@trazia.ec'
        self.usuario.set_password('Vieja2026!x')
        self.usuario.save()

    def pedir(self, email):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse('cuentas:clave_olvide'), {'email': email})

    def test_el_login_enlaza_a_recuperar_la_contrasena(self):
        self.assertContains(self.client.get(reverse('cuentas:login')), reverse('cuentas:clave_olvide'))

    def test_recuperar_la_contrasena_de_punta_a_punta(self):
        respuesta = self.pedir('DTorres@trazia.ec')  # sin distinguir mayúsculas
        self.assertRedirects(respuesta, reverse('cuentas:clave_enviada'))
        correo_enviado, = mail.outbox
        self.assertEqual(correo_enviado.to, ['dtorres@trazia.ec'])
        self.assertIn('Restablece tu contraseña', correo_enviado.subject)
        self.assertIn('Elegir una contraseña nueva', correo_enviado.alternatives[0][0])
        enlace = re.search(r'https?://[^/\s]+(/cuentas/clave/nueva/\S+/)', correo_enviado.body).group(1)

        formulario = self.client.get(enlace, follow=True)  # Django cambia el token por una sesión
        self.assertContains(formulario, 'Elige una contraseña nueva')
        respuesta = self.client.post(formulario.redirect_chain[-1][0],
                                     {'new_password1': 'Nueva2026!xy', 'new_password2': 'Nueva2026!xy'})
        self.assertRedirects(respuesta, reverse('cuentas:clave_lista'))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('Nueva2026!xy'))
        self.assertTrue(RegistroActividad.objects.filter(accion='restablecer_clave', usuario=self.usuario).exists())
        # El enlace sirve una sola vez
        self.assertContains(self.client.get(enlace, follow=True), 'El enlace ya no sirve')

    def test_no_revela_si_el_correo_existe(self):
        respuesta = self.pedir('nadie@trazia.ec')
        self.assertRedirects(respuesta, reverse('cuentas:clave_enviada'))
        self.assertEqual(mail.outbox, [])

    def test_una_cuenta_pendiente_de_aprobacion_no_recibe_enlace(self):
        self.usuario.is_active = False
        self.usuario.save()
        self.pedir('dtorres@trazia.ec')
        self.assertEqual(mail.outbox, [])


class AvisosFlujoTests(BaseRequisitos):

    def setUp(self):
        super().setUp()
        for usuario, email in ((self.analista, 'analista@trazia.ec'), (self.revisor, 'revisor@trazia.ec')):
            usuario.email = email
            usuario.save()

    def enviar(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.enviar_todos()

    def test_al_enviar_avisa_al_revisor_con_un_solo_correo(self):
        self.preparar()
        self.enviar()
        aviso, = mail.outbox
        self.assertEqual(aviso.to, ['revisor@trazia.ec'])
        self.assertIn('3 requisitos esperan tu revisión', aviso.subject)
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.assertIn(codigo, aviso.body)
        self.assertIn('/revision/?proyecto=', aviso.body)
        self.assertIn('Mi perfil', aviso.body)

    def test_observar_y_aprobar_avisan_al_analista(self):
        self.preparar()
        self.enviar()
        mail.outbox.clear()
        self.client.force_login(self.revisor)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('revision:observar', args=[self.proyecto.pk, 'RF-002']),
                             {'categoria': 'ambiguedad', 'texto': 'Precisa qué es «rápido».'})
            self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-001']))
        observado, aprobado = mail.outbox
        self.assertEqual((observado.to, aprobado.to), (['analista@trazia.ec'], ['analista@trazia.ec']))
        self.assertIn('RF-002 fue observado', observado.subject)
        self.assertIn('Precisa qué es «rápido».', observado.body)  # el texto plano no se escapa
        self.assertIn('RF-001 quedó aprobado', aprobado.subject)

    def test_quien_desactiva_los_avisos_no_los_recibe(self):
        perfil = perfil_de(self.revisor)
        perfil.recibir_avisos = False
        perfil.save()
        self.preparar()
        self.enviar()
        self.assertEqual(mail.outbox, [])

    def test_desactivar_los_avisos_desde_mi_perfil(self):
        self.client.force_login(self.revisor)
        self.client.post(reverse('cuentas:perfil'), {'accion': 'datos', 'first_name': 'María',
                                                     'email': 'revisor@trazia.ec'})  # interruptor apagado
        self.assertFalse(perfil_de(Usuario.objects.get(pk=self.revisor.pk)).recibir_avisos)

    def test_si_el_servidor_de_correo_falla_la_accion_igual_se_guarda(self):
        self.preparar()
        with mock.patch('django.core.mail.EmailMultiAlternatives.send', side_effect=OSError('SMTP caído')), \
                self.assertLogs('apps.core.correo', 'ERROR'):
            self.enviar()
        self.assertEqual(self.proyecto.requisitos.filter(estado='en_revision').count(), 3)


class AvisosSolicitudesTests(TestCase):

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        self.admin.email = 'admin@trazia.ec'
        self.admin.save()

    def test_registro_avisa_a_los_administradores_y_la_decision_a_la_persona(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('cuentas:registro'), {
                'first_name': 'Ana', 'last_name': 'Vera', 'email': 'ana@utm.ec', 'organizacion': 'UTM',
                'rol_solicitado': 'Analista de requisitos', 'password1': 'Requisitos#Claros26',
                'password2': 'Requisitos#Claros26', 'acepta': 'on'})
        self.assertEqual(SolicitudCuenta.objects.filter(estado=EstadoSolicitud.PENDIENTE).count(), 1)
        aviso, = mail.outbox
        self.assertEqual(aviso.to, ['admin@trazia.ec'])
        self.assertIn('ana@utm.ec', aviso.body)

        mail.outbox.clear()
        self.client.force_login(self.admin)
        solicitud = SolicitudCuenta.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('cuentas:resolver_solicitud', args=[solicitud.pk]),
                             {'accion': 'aprobar', 'rol': 'Analista de requisitos'})
        aprobada, = mail.outbox
        self.assertEqual(aprobada.to, ['ana@utm.ec'])
        self.assertIn('Tu cuenta fue aprobada', aprobada.subject)
        self.assertIn('/cuentas/login/', aprobada.body)

    def test_los_correos_de_cuenta_llegan_aunque_se_desactiven_los_avisos(self):
        usuario = Usuario.objects.create_user('x', 'x@utm.ec', 'x', is_active=False)
        perfil = perfil_de(usuario)
        perfil.recibir_avisos = False
        perfil.save()
        with self.captureOnCommitCallbacks(execute=True):
            enviados = correo.avisar([usuario], 'Prueba', 'Título', 'Mensaje', de_cuenta=True)
        self.assertEqual((enviados, len(mail.outbox)), (1, 1))
