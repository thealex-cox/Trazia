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

from . import exportar, firmas, srs, versiones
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

    def test_estructura_de_iso_29148_clausula_9_6(self):
        self.preparar()
        doc = srs.armar(self.proyecto, list(SeccionSrs.objects.all()))
        self.assertEqual([s.titulo for s in doc.secciones],
                         ['Introducción', 'Referencias', 'Requisitos específicos', 'Verificación', 'Apéndices'])
        indice = [(numero, titulo) for numero, titulo, _ in doc.indice()]
        for apartado in [('1.3', 'Visión general del producto'), ('1.3.4', 'Limitaciones'), ('1.4', 'Definiciones'),
                         ('3.1', 'Interfaces externas'), ('3.2', 'Funciones'), ('3.4', 'Requisitos de rendimiento'),
                         ('3.7', 'Atributos del sistema de software'), ('5.3', 'Matriz de trazabilidad')]:
            self.assertIn(apartado, indice)
        # Funcionales por módulo dentro de 3.2; el no funcional de rendimiento en 3.4
        self.assertIn(('3.2.1', 'Gestión de citas'), indice)
        requisitos = doc.secciones[2].bloques
        inicio_34 = next(i for i, b in enumerate(requisitos) if b.tipo == 'subtitulo' and b.texto.endswith('rendimiento'))
        self.assertEqual(requisitos[inicio_34 + 1].codigo, 'RNF-001')
        self.assertTrue(doc.es_borrador)
        # Verificación: método y criterio de cada requisito; trazabilidad con el texto de origen
        verificacion = doc.secciones[3].bloques[-1].filas
        self.assertEqual(verificacion[0][:2], ['RF-001', 'Prueba'])
        trazabilidad = doc.secciones[4].bloques[-1].filas
        self.assertEqual(trazabilidad[0][0], 'RF-001')
        self.assertIn('pacientes puedan sacar su cita', trazabilidad[0][2])

    def test_cada_requisito_tiene_su_ficha_de_atributos_iso_29148(self):
        self.preparar()
        doc = srs.armar(self.proyecto, list(SeccionSrs.objects.all()))
        fichas = {b.codigo: dict(b.atributos) for s in doc.secciones for b in s.bloques if b.tipo == 'requisito'}
        self.assertEqual(set(fichas), {'RF-001', 'RF-002', 'RNF-001'})
        rf = fichas['RF-001']
        self.assertEqual(rf['Tipo'], 'Funcional')
        self.assertTrue(rf['Prioridad (MoSCoW)'].startswith(('Must', 'Should', 'Could', 'Won\'t', 'Sin asignar')))
        self.assertIn('Texto directo #1', rf['Fuente'])
        self.assertTrue(rf['Método de verificación'].startswith('Prueba'))
        self.assertIn('Estado', rf)
        self.assertTrue(fichas['RNF-001']['Tipo'].startswith('No funcional · ISO/IEC 25010:'))

    def test_versiones_anteriores_sin_ficha_se_siguen_dibujando(self):
        self.preparar()
        datos = srs.a_dict(srs.armar(self.proyecto, list(SeccionSrs.objects.all()), version='1.0'))
        for seccion in datos['secciones']:  # así guardaban los requisitos las versiones anteriores a la ficha
            for bloque in seccion['bloques']:
                if bloque['tipo'] == 'requisito':
                    del bloque['atributos']
                    bloque['detalles'] = 'Prioridad: Must · Estado: Borrador'
        antiguo = srs.desde_dict(datos)
        self.assertIsNone(next(b for s in antiguo.secciones for b in s.bloques if b.tipo == 'requisito').atributos)
        textos = '\n'.join(p.text for p in DocumentoWord(io.BytesIO(exportar.exportar_docx(antiguo))).paragraphs)
        self.assertIn('Prioridad: Must · Estado: Borrador', textos)
        self.assertTrue(exportar.exportar_pdf(antiguo).startswith(b'%PDF'))

    def test_secciones_elegidas_se_numeran_de_nuevo(self):
        doc = srs.armar(self.proyecto, list(SeccionSrs.objects.filter(numero__in=[3, 5])))
        self.assertEqual([(s.numero, s.titulo) for s in doc.secciones],
                         [(1, 'Requisitos específicos'), (2, 'Apéndices')])

    def test_el_contenido_guardado_se_puede_volver_a_dibujar(self):
        self.preparar()
        doc = srs.armar(self.proyecto, list(SeccionSrs.objects.all()), version='1.0')
        copia = srs.desde_dict(srs.a_dict(doc))
        self.assertEqual(copia.indice(), doc.indice())
        self.assertEqual(copia, doc)

    # --- Versiones y archivos ---

    def test_genera_borrador_con_docx_y_pdf_validos(self):
        self.preparar()
        self.generar()
        version = VersionSrs.objects.get()
        self.assertTrue(version.es_borrador)
        self.assertEqual(version.requisitos.count(), 3)
        docx = version.exportaciones.get(formato='docx').archivo.read()
        word = DocumentoWord(io.BytesIO(docx))
        textos = '\n'.join(p.text for p in word.paragraphs)
        celdas = '\n'.join(c.text for t in word.tables for fila in t.rows for c in fila.cells)
        self.assertIn('BORRADOR', textos)
        # Cada requisito va en su ficha de atributos (tabla): el enunciado y sus atributos ISO 29148
        self.assertIn('Cuando el paciente agende, el sistema deberá enviar el correo.', celdas)
        for atributo in ('Enunciado', 'Prioridad (MoSCoW)', 'Fuente', 'Método de verificación'):
            self.assertIn(atributo, celdas)
        for titulo in ('Control de versiones', 'Firmas', 'Índice', '1. Introducción', '3.2 Funciones',
                       '4. Verificación', '5.3 Matriz de trazabilidad'):
            self.assertIn(titulo, textos)
        pdf = version.exportaciones.get(formato='pdf').archivo.read()
        self.assertTrue(pdf.startswith(b'%PDF'))
        # Se guardan la huella del PDF, el código de verificación y el contenido para el PDF firmado
        self.assertEqual(version.hash_pdf, firmas.huella(pdf))
        self.assertEqual(len(version.codigo_verificacion), 12)
        self.assertEqual(version.contenido['version'], '1.0')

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

    # --- Firmas (elaboró / revisó / aprobó) ---

    def firmar(self, usuario, version, clave='x'):
        self.client.force_login(usuario)
        return self.client.post(reverse('documentos:firmar', args=[self.proyecto.pk, version.pk]),
                                {'clave': clave}, follow=True)

    def definitiva(self):
        self.aprobar_todo()
        self.generar('1.0')
        return VersionSrs.objects.get()

    def test_firmas_en_orden_aprueban_el_srs_y_generan_el_pdf_firmado(self):
        version = self.definitiva()
        self.assertEqual([p.tipo for p in firmas.puestos(version)], ['elaboro', 'aprobo'])
        # El revisor aprueba al final: antes debe firmar quien elaboró
        respuesta = self.firmar(self.revisor, version)
        self.assertContains(respuesta, 'Se aprueba al final')
        self.assertFalse(version.firmas.exists())

        self.firmar(self.analista, version)
        self.firmar(self.revisor, version)
        version.refresh_from_db()
        self.assertEqual(list(version.firmas.values_list('tipo', 'usuario__username')),
                         [('elaboro', 'analista'), ('aprobo', 'revisor')])
        self.assertTrue(all(f.hash_documento == version.hash_pdf for f in version.firmas.all()))
        self.assertEqual(version.aprobado_por, self.revisor)          # firmar «Aprobó» aprueba la versión
        firmado = version.exportaciones.get(formato='firmado').archivo.read()
        self.assertTrue(firmado.startswith(b'%PDF'))
        self.assertNotEqual(firmas.huella(firmado), version.hash_pdf)
        descarga = self.client.get(reverse('documentos:descargar', args=[self.proyecto.pk, version.pk, 'firmado']))
        self.assertEqual(descarga['Content-Disposition'], 'attachment; filename="PRY-001_SRS_v1.0_firmado.pdf"')

    def test_la_firma_pide_la_contrasena(self):
        version = self.definitiva()
        respuesta = self.firmar(self.analista, version, clave='otra')
        self.assertContains(respuesta, 'La contraseña no es correcta')
        self.assertFalse(version.firmas.exists())

    def test_borradores_no_se_firman_y_nadie_firma_dos_veces(self):
        self.preparar()
        self.generar('1.0')
        borrador = VersionSrs.objects.get()
        self.firmar(self.analista, borrador)
        self.assertFalse(borrador.firmas.exists())
        self.aprobar_todo()
        self.generar('1.1')
        version = VersionSrs.objects.get(numero_version='1.1')
        self.firmar(self.analista, version)
        self.firmar(self.analista, version)
        self.assertEqual(version.firmas.count(), 1)

    def test_puestos_por_funcion_de_revision(self):
        from apps.catalogos.models import FuncionRevision
        from apps.proyectos.models import ProyectoMiembro, RolMiembro
        from apps.proyectos.tests import crear_usuario
        negocio, calidad = FuncionRevision.objects.get(nombre='Negocio'), FuncionRevision.objects.get(nombre='Calidad (QA)')
        version = self.definitiva()
        # El equipo de revisión con funciones (los puestos se calculan con el equipo actual)
        self.proyecto.proyectomiembro_set.filter(usuario=self.revisor).update(funcion_revision=negocio)
        qa = crear_usuario('qa', 'Revisor / Interesado', 'Lucía')
        ProyectoMiembro.objects.create(proyecto=self.proyecto, usuario=qa, rol_en_proyecto=RolMiembro.REVISOR,
                                       funcion_revision=calidad)
        self.assertEqual([(p.tipo, p.cargo) for p in firmas.puestos(version)],
                         [('elaboro', 'Analista líder'), ('reviso', 'Revisor · Calidad (QA)'),
                          ('aprobo', 'Revisor · Negocio (aprobación)')])
        # Negocio no aprueba hasta que firme la revisora de Calidad
        self.firmar(self.analista, version)
        self.firmar(self.revisor, version)
        self.assertEqual(version.firmas.count(), 1)
        self.firmar(qa, version)
        self.firmar(self.revisor, version)
        self.assertEqual(version.firmas.count(), 3)
        self.assertTrue(firmas.completa(version))

    def test_aprobar_el_srs_cierra_el_proyecto_y_una_version_nueva_lo_reabre(self):
        version = self.definitiva()
        self.proyecto.refresh_from_db()
        self.assertIsNone(self.proyecto.fecha_cierre)
        self.firmar(self.analista, version)
        self.firmar(self.revisor, version)
        self.proyecto.refresh_from_db()
        self.assertEqual(self.proyecto.fecha_cierre, timezone.localdate())
        self.assertEqual(self.proyecto.situacion, SituacionProyecto.FINALIZADO)
        self.client.force_login(self.analista)
        self.generar('1.1')
        self.proyecto.refresh_from_db()
        self.assertIsNone(self.proyecto.fecha_cierre)
        self.assertEqual(self.proyecto.situacion, SituacionProyecto.EN_CURSO)

    def test_revisor_no_genera(self):
        self.aprobar_todo()
        self.client.force_login(self.revisor)
        self.assertEqual(self.generar('2.0').status_code, 403)

    # --- Verificación pública (QR) ---

    def test_pagina_de_verificacion_publica(self):
        version = self.definitiva()
        self.firmar(self.analista, version)
        self.firmar(self.revisor, version)
        self.client.logout()
        url = reverse('documentos:verificar', args=[version.codigo_verificacion])
        pagina = self.client.get(url)
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, version.hash_pdf)
        self.assertContains(pagina, 'Elaboró')
        # Comprobar un PDF: el original coincide, uno alterado no
        original = version.exportaciones.get(formato='pdf').archivo.read()
        from django.core.files.uploadedfile import SimpleUploadedFile
        bien = self.client.post(url, {'pdf': SimpleUploadedFile('srs.pdf', original)})
        self.assertContains(bien, 'Coincide')
        mal = self.client.post(url, {'pdf': SimpleUploadedFile('srs.pdf', original + b'%')})
        self.assertContains(mal, 'No coincide')
        self.assertContains(self.client.get(reverse('documentos:verificar', args=['NOEXISTE'])), 'No existe')

    def test_firma_con_certificado_sin_pyhanko_avisa(self):
        from . import certificado
        if certificado.disponible():
            self.skipTest('pyHanko instalado: se prueba en FirmaCertificadoTests.')
        version = self.definitiva()
        self.firmar(self.analista, version)
        self.firmar(self.revisor, version)
        self.client.force_login(self.analista)
        respuesta = self.client.post(reverse('documentos:firmar_certificado', args=[self.proyecto.pk, version.pk]),
                                     {'clave_certificado': 'x'}, follow=True)
        self.assertContains(respuesta, 'falta la librería pyHanko')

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
        self.assertEqual(pantalla.context['elegidas'], [1, 3])
        self.assertEqual(Requisito.objects.filter(estado=EstadoFlujo.APROBADO).count(), 0)


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class FirmaCertificadoTests(BaseRequisitos):
    """Firma digital con un certificado .p12 de prueba (autofirmado). Necesita pyHanko."""

    def setUp(self):
        from . import certificado
        if not certificado.disponible():
            self.skipTest('pyHanko no está instalado (pip install pyHanko).')
        super().setUp()

    @staticmethod
    def p12(nombre, clave):
        """Certificado autofirmado de prueba en formato PKCS#12."""
        from datetime import datetime, timedelta, timezone as tz

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import pkcs12
        from cryptography.x509.oid import NameOID
        llave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        sujeto = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nombre)])
        ahora = datetime.now(tz.utc)
        cert = (x509.CertificateBuilder().subject_name(sujeto).issuer_name(sujeto).public_key(llave.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(ahora - timedelta(days=1))
                .not_valid_after(ahora + timedelta(days=30))
                .add_extension(x509.KeyUsage(True, True, False, False, False, False, False, False, False), True)
                .sign(llave, hashes.SHA256()))
        return pkcs12.serialize_key_and_certificates(
            b'prueba', llave, cert, None, serialization.BestAvailableEncryption(clave.encode()))

    def test_firma_digital_sobre_el_pdf_firmado(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from pyhanko.pdf_utils.reader import PdfFileReader
        self.preparar()
        self.enviar_todos()
        self.client.force_login(self.revisor)
        for codigo in ('RF-001', 'RF-002', 'RNF-001'):
            self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, codigo]))
        self.client.force_login(self.analista)
        self.client.post(reverse('documentos:generar', args=[self.proyecto.pk]),
                         {'numero': '1.0', 'plantilla': PlantillaSrs.objects.get(nombre__contains='Completa').pk})
        version = VersionSrs.objects.get()
        for usuario in (self.analista, self.revisor):
            self.client.force_login(usuario)
            self.client.post(reverse('documentos:firmar', args=[self.proyecto.pk, version.pk]), {'clave': 'x'})

        url = reverse('documentos:firmar_certificado', args=[self.proyecto.pk, version.pk])
        self.client.force_login(self.analista)
        mala = self.client.post(url, {'certificado': SimpleUploadedFile('yo.p12', self.p12('Daniela', 'clave1')),
                                      'clave_certificado': 'otra'}, follow=True)
        self.assertContains(mala, 'No se pudo abrir el certificado')
        self.client.post(url, {'certificado': SimpleUploadedFile('yo.p12', self.p12('Daniela', 'clave1')),
                               'clave_certificado': 'clave1'})
        self.client.force_login(self.revisor)
        self.client.post(url, {'certificado': SimpleUploadedFile('yo.p12', self.p12('María', 'clave2')),
                               'clave_certificado': 'clave2'})

        digitales = version.firmas.filter(metodo='certificado')
        self.assertEqual(list(digitales.values_list('certificado_titular', flat=True)),
                         ['Common Name: Daniela', 'Common Name: María'])
        pdf = version.exportaciones.get(formato='firmado').archivo.read()
        incrustadas = PdfFileReader(io.BytesIO(pdf)).embedded_signatures
        self.assertEqual(len(incrustadas), 2)
        # Cada firma es criptográficamente válida y cubre el documento sin alteraciones
        # (los certificados de prueba son autofirmados: no se exige que sean de confianza)
        import logging

        from pyhanko.sign.validation import validate_pdf_signature
        logging.disable(logging.CRITICAL)  # pyHanko avisa que el certificado de prueba es autofirmado
        try:
            for firma in incrustadas:
                estado = validate_pdf_signature(firma)
                self.assertTrue(estado.intact)
                self.assertTrue(estado.valid)
        finally:
            logging.disable(logging.NOTSET)
