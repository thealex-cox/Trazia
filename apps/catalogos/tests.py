"""
Pruebas del mantenimiento de catálogos (sin Admin de Django) y de eliminar proyectos.

Ejecutar:  python manage.py test apps.catalogos
"""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.cuentas.roles import ADMINISTRADOR, ANALISTA
from apps.proyectos import pipeline
from apps.proyectos.models import Cliente, FuenteTexto, Proyecto, ProyectoMiembro, RolMiembro
from apps.proyectos.tests import crear_usuario
from apps.requisitos.models import Requisito

from .models import FasePipeline, ModeloLenguaje, PatronEars, ReglaLexica, SubcaracteristicaCalidad, TipoFuente


class CatalogosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command('cargar_catalogos', stdout=StringIO())
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.client.force_login(self.admin)

    def test_pantalla_con_las_cinco_pestanas(self):
        respuesta = self.client.get(reverse('catalogos:index'))
        for pestana in ('#ears', '#iso', '#reglas', '#modelos', '#srs'):
            self.assertContains(respuesta, f'data-bs-target="{pestana}"')

    def test_crear_y_editar_regla(self):
        tipo = ReglaLexica.objects.first().tipo_defecto
        respuesta = self.client.post(reverse('catalogos:nuevo', args=['regla']), {
            'codigo': 'RL-07', 'tipo_defecto': tipo.pk, 'patron': 'pronto, enseguida',
            'accion_sugerida': 'Solicitar un plazo concreto', 'activa': 'on'})
        self.assertRedirects(respuesta, reverse('catalogos:index') + '#reglas', fetch_redirect_response=False)
        regla = ReglaLexica.objects.get(codigo='RL-07')
        self.client.post(reverse('catalogos:editar', args=['regla', regla.pk]), {
            'codigo': 'RL-07', 'tipo_defecto': tipo.pk, 'patron': 'pronto, enseguida, ya mismo',
            'accion_sugerida': 'Solicitar un plazo concreto'})
        regla.refresh_from_db()
        self.assertEqual(regla.patron, 'pronto, enseguida, ya mismo')
        self.assertFalse(regla.activa)

    def test_editar_en_modal(self):
        ajax = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        regla = ReglaLexica.objects.first()
        url = reverse('catalogos:editar', args=['regla', regla.pk])
        self.assertContains(self.client.get(reverse('catalogos:index')), f'href="{url}" data-modal-remoto')
        # Al abrir: solo el formulario, sin la página completa
        respuesta = self.client.get(url, **ajax)
        self.assertTemplateUsed(respuesta, 'catalogos/_modal.html')
        self.assertNotContains(respuesta, '<html')
        # Con errores: vuelve el formulario con los errores para mostrarlo en el mismo modal
        respuesta = self.client.post(url, {'codigo': ''}, **ajax)
        self.assertTemplateUsed(respuesta, 'catalogos/_modal.html')
        self.assertContains(respuesta, 'invalid-feedback')
        # Al guardar: indica a qué pestaña volver
        respuesta = self.client.post(url, {
            'codigo': regla.codigo, 'tipo_defecto': regla.tipo_defecto.pk, 'patron': 'pronto',
            'accion_sugerida': regla.accion_sugerida, 'activa': 'on'}, **ajax)
        self.assertEqual(respuesta.json(), {'url': reverse('catalogos:index') + '#reglas'})
        regla.refresh_from_db()
        self.assertEqual(regla.patron, 'pronto')

    def test_alternar_y_eliminar(self):
        tipo = TipoFuente.objects.create(nombre='Chat de WhatsApp')
        self.client.post(reverse('catalogos:alternar', args=['tipo-fuente', tipo.pk]))
        tipo.refresh_from_db()
        self.assertFalse(tipo.activo)
        self.client.post(reverse('catalogos:eliminar', args=['tipo-fuente', tipo.pk]))
        self.assertFalse(TipoFuente.objects.filter(pk=tipo.pk).exists())

    def test_no_elimina_lo_que_esta_en_uso(self):
        proyecto = Proyecto.objects.create(codigo='PRY-001', nombre='X', cliente=Cliente.objects.create(nombre='C'),
                                           creado_por=self.analista)
        minuta = TipoFuente.objects.get(nombre='Minuta de reunión')
        FuenteTexto.objects.create(proyecto=proyecto, tipo_fuente=minuta, medio_carga='texto', contenido='x' * 30,
                                   cargado_por=self.analista)
        respuesta = self.client.post(reverse('catalogos:eliminar', args=['tipo-fuente', minuta.pk]), follow=True)
        self.assertContains(respuesta, 'está en uso')
        self.assertTrue(TipoFuente.objects.filter(pk=minuta.pk).exists())

    def test_subcaracteristica_nueva_preseleccionada(self):
        sub = SubcaracteristicaCalidad.objects.first()
        url = reverse('catalogos:nuevo', args=['subcaracteristica'])
        respuesta = self.client.get(url, {'caracteristica': sub.caracteristica_calidad_id})
        self.assertEqual(respuesta.context['form'].initial['caracteristica_calidad'], str(sub.caracteristica_calidad_id))
        self.client.post(url, {'caracteristica_calidad': sub.caracteristica_calidad_id, 'nombre': 'Escalabilidad'})
        self.assertTrue(SubcaracteristicaCalidad.objects.filter(nombre='Escalabilidad').exists())

    def test_fases_y_secciones_solo_se_editan(self):
        fase = FasePipeline.objects.get(numero=1)
        self.assertEqual(self.client.get(reverse('catalogos:nuevo', args=['fase'])).status_code, 404)
        self.assertEqual(self.client.post(reverse('catalogos:eliminar', args=['fase', fase.pk])).status_code, 404)
        self.client.post(reverse('catalogos:editar', args=['fase', fase.pk]),
                         {'nombre': 'Extracción', 'descripcion': 'Nueva descripción', 'icono': 'bi-diagram-3'})
        fase.refresh_from_db()
        self.assertEqual(fase.nombre, 'Extracción')

    def test_modelo_local_solo_simulado_y_openai_no_se_activa(self):
        url = reverse('catalogos:nuevo', args=['modelo'])
        respuesta = self.client.post(url, {'nombre': 'Otro', 'proveedor': 'Local', 'identificador_api': 'x', 'activo': 'on'})
        self.assertIn('identificador_api', respuesta.context['form'].errors)
        openai = ModeloLenguaje.objects.get(proveedor='OpenAI')
        self.client.post(reverse('catalogos:alternar', args=['modelo', openai.pk]))
        openai.refresh_from_db()
        self.assertFalse(openai.activo)

    def test_clave_del_modelo_se_guarda_cifrada(self):
        claude = ModeloLenguaje.objects.get(proveedor='Anthropic')
        url = reverse('catalogos:editar', args=['modelo', claude.pk])
        datos = {'nombre': claude.nombre, 'proveedor': 'Anthropic', 'identificador_api': claude.identificador_api,
                 'activo': 'on'}
        self.client.post(url, {**datos, 'clave': 'sk-ant-prueba-1234567890'})
        claude.refresh_from_db()
        self.assertEqual(claude.clave(), 'sk-ant-prueba-1234567890')
        self.assertNotIn('sk-ant-prueba', claude.clave_cifrada)  # no queda en texto plano
        # Al editar se muestra (oculta tras el ojito) para poder verla y copiarla
        pagina = self.client.get(url)
        self.assertContains(pagina, 'value="sk-ant-prueba-1234567890"')
        self.assertContains(pagina, 'data-ver-clave')
        self.assertContains(pagina, 'data-copiar')
        # Vaciar el campo la borra (se usa la del .env)
        self.client.post(url, datos)
        claude.refresh_from_db()
        self.assertFalse(claude.tiene_clave)

    def test_clave_del_modelo_se_usa_antes_que_el_env(self):
        from unittest import mock
        from apps.nlp import proveedores
        claude = ModeloLenguaje.objects.get(proveedor='Anthropic')
        with mock.patch.dict('os.environ', {'ANTHROPIC_API_KEY': '', 'ANTHROPIC_AUTH_TOKEN': ''}):
            with self.assertRaises(Exception):
                proveedores.validar(claude)
            claude.guardar_clave('sk-ant-propia')
            proveedores.validar(claude)  # ya no falla: usa la clave propia

    def test_patron_inactivo_no_se_ofrece_al_validar(self):
        opcional = PatronEars.objects.get(nombre='Opcional')
        self.client.post(reverse('catalogos:alternar', args=['patron', opcional.pk]))
        self.assertFalse(PatronEars.objects.filter(activo=True, nombre='Opcional').exists())

    def test_solo_administrador(self):
        self.client.force_login(self.analista)
        self.assertEqual(self.client.get(reverse('catalogos:nuevo', args=['regla'])).status_code, 403)

    def test_tipo_desconocido(self):
        self.assertEqual(self.client.get(reverse('catalogos:nuevo', args=['nada'])).status_code, 404)


class EliminarProyectoTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command('cargar_catalogos', stdout=StringIO())
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.proyecto = Proyecto.objects.create(codigo='PRY-001', nombre='Citas',
                                                cliente=Cliente.objects.create(nombre='Clínica'), creado_por=self.analista)
        ProyectoMiembro.objects.create(proyecto=self.proyecto, usuario=self.analista, rol_en_proyecto=RolMiembro.ANALISTA)
        fuente = FuenteTexto.objects.create(
            proyecto=self.proyecto, tipo_fuente=TipoFuente.objects.first(), medio_carga='texto',
            contenido='El médico tiene que poder ver su agenda del día.', cargado_por=self.analista)
        pipeline.ejecutar(self.proyecto, self.analista, [fuente], ModeloLenguaje.objects.get(identificador_api='simulado'))
        self.url = reverse('proyectos:eliminar', args=[self.proyecto.pk])

    def test_pide_el_codigo_y_borra_todo(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {'confirmacion': 'otra cosa'})
        self.assertTrue(Proyecto.objects.filter(pk=self.proyecto.pk).exists())
        respuesta = self.client.post(self.url, {'confirmacion': 'pry-001'})
        self.assertRedirects(respuesta, reverse('proyectos:lista'))
        self.assertFalse(Proyecto.objects.exists())
        self.assertFalse(Requisito.objects.exists())

    def test_analista_no_puede_eliminar(self):
        self.client.force_login(self.analista)
        self.assertEqual(self.client.post(self.url, {'confirmacion': 'PRY-001'}).status_code, 403)
        self.assertTrue(Proyecto.objects.filter(pk=self.proyecto.pk).exists())
