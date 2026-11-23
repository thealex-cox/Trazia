"""
Pruebas de la Parte 3: ingesta de texto (texto directo y archivos).

Ejecutar:  python manage.py test apps.proyectos
"""

import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.catalogos.models import TipoFuente
from apps.core.models import RegistroActividad
from apps.cuentas.roles import ANALISTA, REVISOR

from . import texto
from .models import Cliente, EjecucionPipeline, FuenteTexto, Proyecto, ProyectoMiembro, RolMiembro
from .tests import crear_usuario

TEXTO_ES = ('Bueno, la idea es que los pacientes puedan sacar su cita desde el celular sin tener que llamar. '
            'Que el sistema sea rápido. Cuando el paciente agende, le debería llegar un correo con la confirmación.')
TEXTO_EN = ('The system shall allow the user to book an appointment from the phone and it should send '
            'an email to the user when the appointment is confirmed by the clinic staff.')

MEDIA_TEMPORAL = tempfile.mkdtemp()


class UtilidadesTextoTests(SimpleTestCase):

    def test_detecta_espanol_e_ingles(self):
        self.assertEqual(texto.detectar_idioma(TEXTO_ES), 'es')
        self.assertEqual(texto.detectar_idioma(TEXTO_EN), 'en')
        self.assertEqual(texto.detectar_idioma('Hola'), '')  # muy corto: no se decide

    def test_decodifica_utf8_con_bom_y_latin1(self):
        self.assertEqual(texto.decodificar('﻿Cita médica'.encode('utf-8')), 'Cita médica')
        self.assertEqual(texto.decodificar('Cita médica'.encode('latin-1')), 'Cita médica')

    def test_limpiar_normaliza_saltos_y_espacios(self):
        self.assertEqual(texto.limpiar('  Uno  \r\n\r\n\r\n\r\nDos\r\n'), 'Uno\n\nDos')


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class IngestaTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cls.minuta = TipoFuente.objects.create(nombre='Minuta de reunión')
        cls.proyecto = Proyecto.objects.create(
            codigo='PRY-001', nombre='Citas', cliente=Cliente.objects.create(nombre='Clínica'),
            creado_por=cls.analista)
        ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=cls.analista, rol_en_proyecto=RolMiembro.ANALISTA)
        ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=cls.revisor, rol_en_proyecto=RolMiembro.REVISOR)
        cls.url = reverse('proyectos:ingesta', args=[cls.proyecto.pk])

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.client.force_login(self.analista)

    def enviar(self, **datos):
        return self.client.post(self.url, {'tipo_fuente': self.minuta.pk, 'fecha_fuente': '2026-09-28', **datos})

    # --- Texto directo ---

    def test_guarda_texto_directo(self):
        respuesta = self.enviar(medio_carga='texto', contenido='  ' + TEXTO_ES + '  ')
        self.assertRedirects(respuesta, self.url)
        fuente = FuenteTexto.objects.get()
        self.assertEqual(fuente.contenido, TEXTO_ES)          # sin espacios sobrantes
        self.assertEqual(fuente.medio_carga, 'texto')
        self.assertEqual(fuente.tamano_bytes, len(TEXTO_ES.encode('utf-8')))
        self.assertEqual(fuente.cargado_por, self.analista)
        self.assertTrue(RegistroActividad.objects.filter(accion='cargar_fuente').exists())

    def test_textos_se_numeran_por_proyecto_sin_reutilizar_numeros(self):
        otro = Proyecto.objects.create(codigo='PRY-002', nombre='Otro', cliente=self.proyecto.cliente,
                                       creado_por=self.analista)
        crear = lambda proyecto: FuenteTexto.objects.create(  # noqa: E731
            proyecto=proyecto, tipo_fuente=self.minuta, medio_carga='texto', contenido=TEXTO_ES,
            cargado_por=self.analista)
        primero, segundo = crear(self.proyecto), crear(self.proyecto)
        del_otro = crear(otro)  # el id global ya va en 3, pero en su proyecto es el primero
        self.assertEqual((primero.numero, segundo.numero, del_otro.numero), (1, 2, 1))
        self.assertEqual(str(del_otro), 'Texto directo #1')
        segundo.delete()
        self.assertEqual(crear(self.proyecto).numero, 3)  # el #2 borrado no se reutiliza
        primero.save()  # volver a guardar no cambia el número
        primero.refresh_from_db()
        self.assertEqual(primero.numero, 1)

    def test_rechaza_texto_corto_o_en_ingles(self):
        for contenido in ('Muy corto', TEXTO_EN):
            respuesta = self.enviar(medio_carga='texto', contenido=contenido)
            self.assertEqual(respuesta.status_code, 200)
            self.assertTrue(respuesta.context['form'].errors['contenido'])
        self.assertFalse(FuenteTexto.objects.exists())

    # --- Archivos ---

    def test_guarda_varios_archivos_como_fuentes_separadas(self):
        archivos = [
            SimpleUploadedFile('minuta.txt', TEXTO_ES.encode('utf-8')),
            SimpleUploadedFile('notas.md', TEXTO_ES.encode('latin-1')),
        ]
        self.assertRedirects(self.enviar(medio_carga='archivo', archivos=archivos), self.url)
        self.assertEqual(sorted(FuenteTexto.objects.values_list('nombre_archivo', flat=True)), ['minuta.txt', 'notas.md'])
        for fuente in FuenteTexto.objects.all():
            self.assertEqual(fuente.contenido, TEXTO_ES)    # ambas codificaciones se leen bien
            self.assertTrue(fuente.archivo)

    def test_rechaza_extension_no_permitida_sin_guardar_nada(self):
        archivos = [SimpleUploadedFile('ok.txt', TEXTO_ES.encode()), SimpleUploadedFile('malo.pdf', b'%PDF')]
        respuesta = self.enviar(medio_carga='archivo', archivos=archivos)
        self.assertIn('malo.pdf', str(respuesta.context['form'].errors['archivos']))
        self.assertFalse(FuenteTexto.objects.exists())

    def test_archivo_sin_seleccionar(self):
        respuesta = self.enviar(medio_carga='archivo')
        self.assertTrue(respuesta.context['form'].errors['archivos'])

    # --- Permisos, ver, descargar y eliminar ---

    def test_revisor_no_accede_a_ingesta_pero_puede_ver_la_fuente(self):
        self.enviar(medio_carga='archivo', archivos=[SimpleUploadedFile('minuta.txt', TEXTO_ES.encode())])
        fuente = FuenteTexto.objects.get()
        self.client.force_login(self.revisor)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertContains(self.client.get(reverse('proyectos:ver_fuente', args=[self.proyecto.pk, fuente.pk])),
                            'sacar su cita')
        descarga = self.client.get(reverse('proyectos:descargar_fuente', args=[self.proyecto.pk, fuente.pk]))
        self.assertEqual(b''.join(descarga.streaming_content), TEXTO_ES.encode())

    def test_eliminar_fuente(self):
        self.enviar(medio_carga='texto', contenido=TEXTO_ES)
        fuente = FuenteTexto.objects.get()
        self.client.post(reverse('proyectos:eliminar_fuente', args=[self.proyecto.pk, fuente.pk]))
        self.assertFalse(FuenteTexto.objects.exists())

    def test_no_elimina_fuente_ya_procesada(self):
        from apps.catalogos.models import ModeloLenguaje
        self.enviar(medio_carga='texto', contenido=TEXTO_ES)
        fuente = FuenteTexto.objects.get()
        ejecucion = EjecucionPipeline.objects.create(
            proyecto=self.proyecto, ejecutado_por=self.analista,
            modelo_lenguaje=ModeloLenguaje.objects.create(nombre='Simulado', proveedor='Local', identificador_api='s'))
        ejecucion.fuentes.add(fuente)
        self.client.post(reverse('proyectos:eliminar_fuente', args=[self.proyecto.pk, fuente.pk]))
        self.assertTrue(FuenteTexto.objects.filter(pk=fuente.pk).exists())
