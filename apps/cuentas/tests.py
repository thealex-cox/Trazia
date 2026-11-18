"""
Pruebas de la gestión de usuarios y del perfil (sin Admin de Django).

Ejecutar:  python manage.py test apps.cuentas
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.proyectos.models import Cliente, Proyecto, ProyectoMiembro, RolMiembro
from apps.proyectos.tests import crear_usuario

from .roles import ADMINISTRADOR, ANALISTA, REVISOR, rol_de

Usuario = get_user_model()
CLAVE = 'FitLife2026!'
CLAVE_REGISTRO = 'Requisitos#Claros26'


class UsuariosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cls.proyecto = Proyecto.objects.create(codigo='PRY-001', nombre='Citas',
                                               cliente=Cliente.objects.create(nombre='Clínica'), creado_por=cls.admin)
        ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=cls.analista, rol_en_proyecto=RolMiembro.ANALISTA)

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.client.force_login(self.admin)

    def datos(self, **cambios):
        base = {'username': 'cmendez', 'first_name': 'Carla', 'last_name': 'Méndez', 'email': 'cmendez@fitlife.ec',
                'rol': REVISOR, 'password1': CLAVE, 'password2': CLAVE, 'is_active': 'on'}
        base.update(cambios)
        return {k: v for k, v in base.items() if v is not None}

    # --- Crear ---

    def test_crear_usuario_con_rol(self):
        respuesta = self.client.post(reverse('cuentas:crear_usuario'), self.datos())
        self.assertRedirects(respuesta, reverse('cuentas:usuarios'))
        carla = Usuario.objects.get(username='cmendez')
        self.assertEqual(rol_de(carla), REVISOR)
        self.assertTrue(carla.check_password(CLAVE))
        self.assertFalse(carla.is_staff)
        self.assertTrue(self.client.login(username='cmendez@fitlife.ec', password=CLAVE))  # entra con el correo

    def test_crear_valida_contrasena_y_correo(self):
        respuesta = self.client.post(reverse('cuentas:crear_usuario'),
                                     self.datos(password1='123', password2='123', email='DTORRES@x.ec'))
        Usuario.objects.filter(pk=self.analista.pk).update(email='dtorres@x.ec')
        respuesta = self.client.post(reverse('cuentas:crear_usuario'),
                                     self.datos(password1='123', password2='123', email='DTORRES@x.ec'))
        form = respuesta.context['form']
        self.assertIn('password1', form.errors)
        self.assertIn('email', form.errors)
        self.assertTrue(respuesta.context['abrir_modal'])
        self.assertFalse(Usuario.objects.filter(username='cmendez').exists())

    def test_solo_el_administrador_gestiona_usuarios(self):
        self.client.force_login(self.analista)
        self.assertEqual(self.client.post(reverse('cuentas:crear_usuario'), self.datos()).status_code, 403)
        self.assertEqual(self.client.get(reverse('cuentas:editar_usuario', args=[self.revisor.pk])).status_code, 403)

    # --- Editar ---

    def test_editar_sin_cambiar_contrasena(self):
        self.revisor.set_password('Original2026!')
        self.revisor.save()
        self.client.post(reverse('cuentas:editar_usuario', args=[self.revisor.pk]),
                         self.datos(username='revisor', email='mleon@x.ec', password1='', password2=''))
        self.revisor.refresh_from_db()
        self.assertEqual(self.revisor.email, 'mleon@x.ec')
        self.assertTrue(self.revisor.check_password('Original2026!'))

    def test_cambiar_rol_actualiza_el_rol_en_sus_proyectos(self):
        ProyectoMiembro.objects.create(proyecto=self.proyecto, usuario=self.revisor, rol_en_proyecto=RolMiembro.REVISOR)
        self.client.post(reverse('cuentas:editar_usuario', args=[self.revisor.pk]),
                         self.datos(username='revisor', email='r@x.ec', rol=ANALISTA, password1='', password2=''))
        self.assertEqual(rol_de(Usuario.objects.get(pk=self.revisor.pk)), ANALISTA)
        self.assertEqual(ProyectoMiembro.objects.get(usuario=self.revisor).rol_en_proyecto, RolMiembro.ANALISTA)

    def test_protecciones(self):
        url_admin = reverse('cuentas:editar_usuario', args=[self.admin.pk])
        # No puede quitarse su propio rol ni desactivarse
        respuesta = self.client.post(url_admin, self.datos(username='admin', email='a@x.ec', rol=ANALISTA,
                                                           password1='', password2=''))
        self.assertIn('No puedes cambiar tu propio rol.', respuesta.context['form'].non_field_errors())
        # El único analista de un proyecto no puede dejar de serlo
        respuesta = self.client.post(reverse('cuentas:editar_usuario', args=[self.analista.pk]),
                                     self.datos(username='analista', email='d@x.ec', rol=REVISOR,
                                                password1='', password2=''))
        self.assertIn('PRY-001', str(respuesta.context['form'].non_field_errors()))
        self.assertEqual(rol_de(Usuario.objects.get(pk=self.analista.pk)), ANALISTA)

    def test_no_queda_sin_administradores(self):
        # Desde la pantalla no se alcanza (quien edita ya es otro administrador activo), así que
        # se prueba el formulario directamente: el único administrador no puede perder el rol.
        from .forms import UsuarioForm
        form = UsuarioForm(self.datos(username='admin', email='a@x.ec', rol=REVISOR, password1='', password2=''),
                           instance=self.admin, actor=None)
        self.assertFalse(form.is_valid())
        self.assertIn('único administrador activo', str(form.non_field_errors()))
        # Con otro administrador activo, sí se permite desactivarlo
        otro = crear_usuario('admin2', ADMINISTRADOR, 'Otro')
        self.client.force_login(otro)
        respuesta = self.client.post(reverse('cuentas:editar_usuario', args=[self.admin.pk]),
                                     self.datos(username='admin', email='a@x.ec', rol=ADMINISTRADOR,
                                                is_active=None, password1='', password2=''))
        self.assertRedirects(respuesta, reverse('cuentas:usuarios'))
        self.assertFalse(Usuario.objects.get(pk=self.admin.pk).is_active)

    # --- Asignar proyectos ---

    def test_asignar_y_quitar_proyectos(self):
        url = reverse('cuentas:asignar_proyectos', args=[self.revisor.pk])
        self.client.post(url, {'proyectos': [self.proyecto.pk]})
        miembro = ProyectoMiembro.objects.get(usuario=self.revisor)
        self.assertEqual(miembro.rol_en_proyecto, RolMiembro.REVISOR)
        self.client.post(url, {})
        self.assertFalse(ProyectoMiembro.objects.filter(usuario=self.revisor).exists())

    def test_editar_y_asignar_en_modal(self):
        ajax = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        editar = reverse('cuentas:editar_usuario', args=[self.revisor.pk])
        asignar = reverse('cuentas:asignar_proyectos', args=[self.revisor.pk])
        lista = self.client.get(reverse('cuentas:usuarios'))
        self.assertContains(lista, f'href="{editar}" data-modal-remoto')
        self.assertContains(lista, f'href="{asignar}" data-modal-remoto')
        # Editar: al abrir y con errores responde solo el contenido del modal
        respuesta = self.client.get(editar, **ajax)
        self.assertTemplateUsed(respuesta, 'cuentas/_modal_editar.html')
        self.assertNotContains(respuesta, '<html')
        respuesta = self.client.post(editar, self.datos(username='revisor', email='no-es-correo'), **ajax)
        self.assertTemplateUsed(respuesta, 'cuentas/_modal_editar.html')
        self.assertContains(respuesta, 'invalid-feedback')
        respuesta = self.client.post(editar, self.datos(username='revisor', email='mleon@x.ec',
                                                         password1='', password2=''), **ajax)
        self.assertEqual(respuesta.json(), {'url': reverse('cuentas:usuarios')})
        self.revisor.refresh_from_db()
        self.assertEqual(self.revisor.email, 'mleon@x.ec')
        # Asignar proyectos
        self.assertTemplateUsed(self.client.get(asignar, **ajax), 'cuentas/_modal_proyectos.html')
        respuesta = self.client.post(asignar, {'proyectos': [self.proyecto.pk]}, **ajax)
        self.assertEqual(respuesta.json(), {'url': reverse('cuentas:usuarios')})
        self.assertTrue(ProyectoMiembro.objects.filter(usuario=self.revisor).exists())

    def test_no_quita_al_unico_analista(self):
        respuesta = self.client.post(reverse('cuentas:asignar_proyectos', args=[self.analista.pk]), {})
        self.assertTrue(respuesta.context['form'].errors)
        self.assertTrue(ProyectoMiembro.objects.filter(usuario=self.analista).exists())

    def test_filtros_de_la_lista(self):
        respuesta = self.client.get(reverse('cuentas:usuarios'), {'rol': REVISOR})
        self.assertEqual([u['usuario'] for u in respuesta.context['usuarios']], ['revisor'])
        respuesta = self.client.get(reverse('cuentas:usuarios'), {'q': 'dani'})
        self.assertEqual([u['usuario'] for u in respuesta.context['usuarios']], ['analista'])
        respuesta = self.client.get(reverse('cuentas:usuarios'), {'q': 'maria'})  # sin tilde: María
        self.assertEqual([u['usuario'] for u in respuesta.context['usuarios']], ['revisor'])


class PerfilTests(TestCase):

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.usuario = crear_usuario('analista', ANALISTA, 'Daniela')
        self.usuario.set_password('Analista2026!')
        self.usuario.save()
        self.client.force_login(self.usuario)

    def test_guardar_datos(self):
        self.client.post(reverse('cuentas:perfil'), {'accion': 'datos', 'first_name': 'Daniela',
                                                     'last_name': 'Torres', 'email': 'dtorres@trazia.ec'})
        self.usuario.refresh_from_db()
        self.assertEqual((self.usuario.last_name, self.usuario.email), ('Torres', 'dtorres@trazia.ec'))

    def test_guardar_cargo_y_telefono(self):
        self.client.post(reverse('cuentas:perfil'), {'accion': 'datos', 'first_name': 'Daniela', 'email': 'd@trazia.ec',
                                                     'cargo': 'Analista funcional', 'telefono': '+593  99 123 4567'})
        perfil = Usuario.objects.get(pk=self.usuario.pk).perfil
        self.assertEqual((perfil.cargo, perfil.telefono), ('Analista funcional', '+593 99 123 4567'))
        self.assertContains(self.client.get(reverse('cuentas:perfil')), 'Analista funcional')

    def test_telefono_invalido(self):
        respuesta = self.client.post(reverse('cuentas:perfil'), {'accion': 'datos', 'first_name': 'Daniela',
                                                                 'email': 'd@trazia.ec', 'telefono': 'llámame'})
        self.assertIn('telefono', respuesta.context['form_datos'].errors)

    def test_cambiar_contrasena_sin_cerrar_sesion(self):
        respuesta = self.client.post(reverse('cuentas:perfil'), {
            'accion': 'clave', 'old_password': 'Analista2026!',
            'new_password1': 'Nueva2026!x', 'new_password2': 'Nueva2026!x'})
        self.assertRedirects(respuesta, reverse('cuentas:perfil'))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('Nueva2026!x'))
        self.assertEqual(self.client.get(reverse('cuentas:perfil')).status_code, 200)  # sigue con sesión

    def test_contrasena_actual_incorrecta(self):
        respuesta = self.client.post(reverse('cuentas:perfil'), {
            'accion': 'clave', 'old_password': 'mala', 'new_password1': 'Nueva2026!x', 'new_password2': 'Nueva2026!x'})
        self.assertIn('old_password', respuesta.context['form_clave'].errors)


def _imagen(formato='PNG', tamano=(600, 400), nombre='foto.png'):
    from io import BytesIO

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image
    salida = BytesIO()
    Image.new('RGB', tamano, (200, 80, 40)).save(salida, formato)
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type=f'image/{formato.lower()}')


class FotoPerfilTests(TestCase):

    def setUp(self):
        import shutil
        import tempfile

        from django.test import override_settings
        self.client.defaults['HTTP_HOST'] = 'localhost'
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        ajuste = override_settings(MEDIA_ROOT=media)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.usuario = crear_usuario('analista', ANALISTA, 'Daniela')
        self.client.force_login(self.usuario)

    def subir(self, archivo):
        return self.client.post(reverse('cuentas:perfil'), {'accion': 'foto', 'foto': archivo})

    def test_subir_foto_la_recorta_cuadrada_en_webp(self):
        from PIL import Image

        from .models import LADO_FOTO
        self.assertRedirects(self.subir(_imagen()), reverse('cuentas:perfil'))
        perfil = Usuario.objects.get(pk=self.usuario.pk).perfil
        with Image.open(perfil.foto.path) as imagen:
            self.assertEqual((imagen.format, imagen.size), ('WEBP', (LADO_FOTO, LADO_FOTO)))
        # Se ve en la barra superior y se entrega solo con sesión
        pagina = self.client.get(reverse('cuentas:perfil'))
        self.assertContains(pagina, perfil.foto_url)
        self.assertEqual(self.client.get(reverse('cuentas:foto', args=[self.usuario.pk])).status_code, 200)
        self.client.logout()
        self.assertNotEqual(self.client.get(reverse('cuentas:foto', args=[self.usuario.pk])).status_code, 200)

    def test_reemplazar_y_quitar_foto(self):
        self.subir(_imagen())
        self.subir(_imagen('JPEG', (300, 900), 'otra.jpg'))
        perfil = Usuario.objects.get(pk=self.usuario.pk).perfil
        ruta = perfil.foto.path
        self.client.post(reverse('cuentas:perfil'), {'accion': 'quitar_foto'})
        perfil.refresh_from_db()
        self.assertFalse(perfil.foto)
        import os
        self.assertFalse(os.path.exists(ruta))
        self.assertEqual(self.client.get(reverse('cuentas:foto', args=[self.usuario.pk])).status_code, 404)
        self.assertContains(self.client.get(reverse('cuentas:perfil')), '>D</span>')  # vuelven las iniciales

    def test_rechaza_archivos_que_no_son_imagen(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        respuesta = self.subir(SimpleUploadedFile('falsa.png', b'no soy una imagen', content_type='image/png'))
        self.assertTrue(respuesta.context['form_foto'].errors)
        respuesta = self.subir(_imagen('GIF', nombre='animada.gif'))
        self.assertTrue(respuesta.context['form_foto'].errors)

    def test_rechaza_imagenes_pesadas(self):
        from unittest import mock
        with mock.patch('apps.cuentas.forms.MAX_FOTO', 10):
            respuesta = self.subir(_imagen())
        self.assertIn('3 MB', str(respuesta.context['form_foto'].errors))

    def test_la_foto_aparece_en_el_equipo_del_proyecto(self):
        self.subir(_imagen())
        admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        proyecto = Proyecto.objects.create(codigo='PRY-001', nombre='Citas',
                                           cliente=Cliente.objects.create(nombre='Clínica'), creado_por=admin)
        ProyectoMiembro.objects.create(proyecto=proyecto, usuario=self.usuario, rol_en_proyecto=RolMiembro.ANALISTA)
        self.client.force_login(admin)
        url = Usuario.objects.get(pk=self.usuario.pk).perfil.foto_url
        self.assertContains(self.client.get(reverse('proyectos:detalle', args=[proyecto.pk])), url)
        self.assertContains(self.client.get(reverse('cuentas:usuarios')), url)


class RegistroTests(TestCase):
    """Registro público con aprobación del administrador."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'

    def registrar(self, **cambios):
        datos = {'first_name': 'Carla', 'last_name': 'Méndez', 'email': 'CMendez@FitLife.ec', 'organizacion': 'FitLife',
                 'rol_solicitado': ANALISTA, 'mensaje': 'Proyecto de reservas', 'password1': CLAVE_REGISTRO, 'password2': CLAVE_REGISTRO}
        datos.update(cambios)
        return self.client.post(reverse('cuentas:registro'), datos)

    def entrar(self, clave=CLAVE_REGISTRO, usuario='cmendez@fitlife.ec'):
        return self.client.post(reverse('cuentas:login'), {'username': usuario, 'password': clave})

    def test_registro_crea_cuenta_inactiva_y_muestra_el_estado(self):
        from .models import SolicitudCuenta
        respuesta = self.registrar()
        self.assertRedirects(respuesta, reverse('cuentas:solicitud_estado'))
        carla = Usuario.objects.get(email='cmendez@fitlife.ec')
        self.assertFalse(carla.is_active)
        self.assertEqual(carla.username, 'cmendez')
        self.assertIsNone(rol_de(carla))
        self.assertEqual(SolicitudCuenta.objects.get().estado, 'pendiente')
        estado = self.client.get(reverse('cuentas:solicitud_estado'))
        self.assertContains(estado, 'Tu solicitud está en revisión')
        self.assertContains(estado, 'No necesitas hacer nada más')

    def test_validaciones(self):
        self.registrar()
        self.assertContains(self.registrar(), 'Ya hay una cuenta o una solicitud con este correo')
        respuesta = self.registrar(email='otra@x.ec', password2='distinta')
        self.assertContains(respuesta, 'Las contraseñas no coinciden')
        respuesta = self.registrar(email='otra@x.ec', rol_solicitado=ADMINISTRADOR)  # nadie pide ser administrador
        self.assertFalse(Usuario.objects.filter(email='otra@x.ec').exists())

    def test_entrar_con_la_cuenta_pendiente_muestra_su_estado(self):
        self.registrar()
        self.client.logout()
        self.client.session.flush()
        self.assertRedirects(self.entrar(), reverse('cuentas:solicitud_estado'))
        self.assertContains(self.client.get(reverse('cuentas:solicitud_estado')), 'en revisión')

    def test_con_clave_incorrecta_no_revela_la_solicitud(self):
        self.registrar()
        self.client.session.flush()
        respuesta = self.entrar(clave='Equivocada2026!')
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Usuario o contraseña incorrectos')

    def test_aprobar_activa_la_cuenta_con_el_rol(self):
        from .models import SolicitudCuenta
        self.registrar()
        solicitud = SolicitudCuenta.objects.get()
        self.client.force_login(self.admin)
        usuarios = self.client.get(reverse('cuentas:usuarios'))
        self.assertContains(usuarios, 'Solicitudes de acceso')
        self.assertNotIn('cmendez', [u['usuario'] for u in usuarios.context['usuarios']])  # aún no está en la tabla
        self.client.post(reverse('cuentas:resolver_solicitud', args=[solicitud.pk]), {'accion': 'aprobar', 'rol': REVISOR})
        carla = Usuario.objects.get(email='cmendez@fitlife.ec')
        self.assertTrue(carla.is_active)
        self.assertEqual(rol_de(carla), REVISOR)
        self.client.logout()
        self.assertRedirects(self.entrar(), reverse('core:dashboard'), fetch_redirect_response=False)
        # No se puede resolver dos veces
        self.client.force_login(self.admin)
        self.client.post(reverse('cuentas:resolver_solicitud', args=[solicitud.pk]), {'accion': 'rechazar', 'motivo': 'x'})
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, 'aprobada')

    def test_aprobar_nunca_da_rol_de_administrador(self):
        from .models import SolicitudCuenta
        self.registrar()
        self.client.force_login(self.admin)
        self.client.post(reverse('cuentas:resolver_solicitud', args=[SolicitudCuenta.objects.get().pk]),
                         {'accion': 'aprobar', 'rol': ADMINISTRADOR})
        self.assertFalse(Usuario.objects.get(email='cmendez@fitlife.ec').is_active)

    def test_rechazar_muestra_el_motivo(self):
        from .models import SolicitudCuenta
        self.registrar()
        self.client.force_login(self.admin)
        self.client.post(reverse('cuentas:resolver_solicitud', args=[SolicitudCuenta.objects.get().pk]),
                         {'accion': 'rechazar', 'motivo': 'No pertenece a la institución'})
        self.client.logout()
        self.assertRedirects(self.entrar(), reverse('cuentas:solicitud_estado'))
        estado = self.client.get(reverse('cuentas:solicitud_estado'))
        self.assertContains(estado, 'Solicitud no aprobada')
        self.assertContains(estado, 'No pertenece a la institución')

    def test_solo_el_administrador_resuelve_y_recibe_el_aviso(self):
        from apps.core.avisos import avisos_de
        from .models import SolicitudCuenta
        self.registrar()
        solicitud = SolicitudCuenta.objects.get()
        self.client.force_login(self.analista)
        self.assertEqual(self.client.post(reverse('cuentas:resolver_solicitud', args=[solicitud.pk]),
                                          {'accion': 'aprobar', 'rol': ANALISTA}).status_code, 403)
        self.assertEqual(avisos_de(self.analista)[0], [])
        avisos, nuevos = avisos_de(self.admin)
        self.assertEqual(avisos[0]['descripcion'], f'Pidió acceso como {ANALISTA}')
        self.assertEqual(nuevos, 1)
