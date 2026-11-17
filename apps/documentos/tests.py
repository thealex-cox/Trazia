"""
Pruebas de la Parte 8: documento SRS (armado, versiones, DOCX/PDF, aprobación, glosario).

Ejecutar:  python manage.py test apps.documentos
"""

import io
import shutil
import tempfile

from docx import Document as DocumentoWord
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.catalogos.models import PlantillaSrs, SeccionSrs
from apps.core.opciones import EstadoEjecucion, EstadoFlujo
from apps.proyectos.models import SituacionProyecto
from apps.requisitos.models import Requisito
from apps.requisitos.tests import BaseRequisitos

from . import srs, versiones
from .models import VersionSrs

MEDIA_TEMPORAL = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class SrsTests(BaseRequisitos):
    """Proyecto con RF-001, RF-002 y RNF-001 generados por el pipeline."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)

    def aprobar_todo(self):
        self.preparar()
        self.enviar_todos()
        self.client.force_login(self.revisor)
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, codigo]))
        self.client.force_login(self.analista)

    def generar(self, numero='1.0', secciones=None):
        datos = {'numero': numero, 'plantilla': PlantillaSrs.objects.get(nombre__contains='Completa').pk}
        if secciones:
            datos['secciones'] = secciones
        return self.client.post(reverse('documentos:generar', args=[self.proyecto.pk]), datos)

    # --- Armado del contenido ---

    def test_documento_agrupa_y_numera_secciones(self):
        self.preparar()
        doc = srs.armar(self.proyecto, list(SeccionSrs.objects.filter(numero__in=[3, 5])))
        self.assertEqual([(s.numero, s.titulo) for s in doc.secciones],
                         [(1, 'Requisitos funcionales'), (2, 'Matriz de trazabilidad')])
        subtitulos = [b.texto for b in doc.secciones[0].bloques if b.tipo == 'subtitulo']
        self.assertEqual(subtitulos, ['Gestión de citas', 'Notificaciones'])  # agrupado por módulo
        self.assertTrue(doc.es_borrador)
        filas = doc.secciones[1].bloques[1].filas
        self.assertEqual(filas[0][0], 'RF-001')
        self.assertIn('pacientes puedan sacar su cita', filas[0][2])         # texto de origen

    # --- Versiones y archivos ---

    def test_genera_borrador_con_docx_y_pdf_validos(self):
        self.preparar()
        self.generar()
        version = VersionSrs.objects.get()
        self.assertTrue(version.es_borrador)
        self.assertEqual(version.requisitos.count(), 3)
        docx = version.exportaciones.get(formato='docx').archivo.read()
        textos = '\n'.join(p.text for p in DocumentoWord(io.BytesIO(docx)).paragraphs)
        self.assertIn('BORRADOR', textos)
        self.assertIn('Cuando el paciente agende, el sistema deberá enviar el correo.', textos)
        pdf = version.exportaciones.get(formato='pdf').archivo.read()
        self.assertTrue(pdf.startswith(b'%PDF'))

    def test_version_definitiva_cierra_la_fase_6(self):
        self.aprobar_todo()
        self.generar()
        self.assertFalse(VersionSrs.objects.get().es_borrador)
        fase6 = self.ejecucion.fases.get(fase_pipeline__numero=6)
        self.assertEqual(fase6.estado, EstadoEjecucion.COMPLETADA)
        self.ejecucion.refresh_from_db()
        self.assertEqual(self.ejecucion.estado, EstadoEjecucion.COMPLETADA)

    def test_numeracion_y_versiones_repetidas(self):
        self.preparar()
        self.assertEqual(versiones.siguiente_numero(self.proyecto), '1.0')
        self.generar('1.0')
        self.assertEqual(versiones.siguiente_numero(self.proyecto), '1.1')
        self.generar('1.0')  # repetida: se rechaza
        self.generar('uno')  # formato inválido
        self.assertEqual(VersionSrs.objects.count(), 1)

    def test_descarga_protegida(self):
        self.preparar()
        self.generar()
        version = VersionSrs.objects.get()
        url = reverse('documentos:descargar', args=[self.proyecto.pk, version.pk, 'pdf'])
        respuesta = self.client.get(url)
        self.assertEqual(respuesta['Content-Disposition'], 'attachment; filename="PRY-001_SRS_v1.0.pdf"')
        from apps.proyectos.tests import crear_usuario
        self.client.force_login(crear_usuario('ajeno', 'Analista de requisitos'))
        self.assertEqual(self.client.get(url).status_code, 404)

    # --- Aprobación del SRS ---

    def test_revisor_aprueba_solo_versiones_definitivas(self):
        self.preparar()
        self.generar('1.0')                          # borrador
        self.aprobar_todo()
        self.generar('1.1')                          # definitiva
        borrador, definitiva = VersionSrs.objects.order_by('numero_version')
        self.client.force_login(self.revisor)
        self.client.post(reverse('documentos:aprobar', args=[self.proyecto.pk, borrador.pk]))
        self.client.post(reverse('documentos:aprobar', args=[self.proyecto.pk, definitiva.pk]))
        borrador.refresh_from_db()
        definitiva.refresh_from_db()
        self.assertIsNone(borrador.aprobado_por)
        self.assertEqual(definitiva.aprobado_por, self.revisor)

    def test_aprobar_el_srs_cierra_el_proyecto_y_una_version_nueva_lo_reabre(self):
        self.aprobar_todo()
        self.generar('1.0')
        self.proyecto.refresh_from_db()
        self.assertIsNone(self.proyecto.fecha_cierre)
        self.client.force_login(self.revisor)
        self.client.post(reverse('documentos:aprobar', args=[self.proyecto.pk, VersionSrs.objects.get().pk]))
        self.proyecto.refresh_from_db()
        self.assertEqual(self.proyecto.fecha_cierre, timezone.localdate())
        self.assertEqual(self.proyecto.situacion, SituacionProyecto.FINALIZADO)
        self.client.force_login(self.analista)
        self.generar('1.1')
        self.proyecto.refresh_from_db()
        self.assertIsNone(self.proyecto.fecha_cierre)
        self.assertEqual(self.proyecto.situacion, SituacionProyecto.EN_CURSO)

    def test_analista_no_aprueba_y_revisor_no_genera(self):
        self.aprobar_todo()
        self.generar()
        version = VersionSrs.objects.get()
        self.assertEqual(self.client.post(reverse('documentos:aprobar', args=[self.proyecto.pk, version.pk])).status_code, 403)
        self.client.force_login(self.revisor)
        self.assertEqual(self.generar('2.0').status_code, 403)

    # --- Glosario y pantalla ---

    def test_glosario_aparece_en_el_documento(self):
        self.preparar()
        url = reverse('documentos:agregar_termino', args=[self.proyecto.pk])
        self.client.post(url, {'termino': 'Cita médica', 'definicion': 'Reserva de un horario con un médico.'})
        self.client.post(url, {'termino': 'cita médica', 'definicion': 'Duplicado que no debe entrar.'})
        self.assertEqual(self.proyecto.glosario.count(), 1)
        pantalla = self.client.get(reverse('documentos:srs', args=[self.proyecto.pk]))
        self.assertContains(pantalla, 'Reserva de un horario con un médico.')
        self.assertIn('Paciente', pantalla.context['candidatos'])          # actor sugerido

    def test_plantilla_resumida_por_defecto(self):
        resumida = PlantillaSrs.objects.get(nombre__contains='Resumida')
        pantalla = self.client.get(reverse('documentos:srs', args=[self.proyecto.pk]), {'plantilla': resumida.pk})
        self.assertEqual(pantalla.context['elegidas'], [1, 3, 4])
        self.assertEqual(Requisito.objects.filter(estado=EstadoFlujo.APROBADO).count(), 0)
