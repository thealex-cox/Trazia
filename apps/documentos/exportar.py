"""
Dibuja un srs.Documento en DOCX (python-docx) y en PDF (reportlab).
Ambas funciones devuelven los bytes del archivo.

Orden del documento (ISO/IEC/IEEE 29148, cláusula 9.6):
    portada · control de versiones · firmas · índice · secciones 1 a 5
El PDF firmado añade al final la constancia de verificación (huella SHA-256 y QR).
"""

import io
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document as DocumentoWord
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

from .srs import NORMA, numerar

COLOR_PRIMARIO = (0x1F, 0x4E, 0x79)
ESTANDAR = f'Conforme a {NORMA}, cláusula 9.6'
HISTORIAL = (['Versión', 'Fecha', 'Autor', 'Descripción', 'Aprobación'], [1, 1.3, 2.2, 2, 2.6])
FIRMAS = (['', 'Nombre', 'Cargo', 'Firma'], [1, 2.3, 2.6, 3.2])


def _estado(documento):
    return 'Borrador' if documento.es_borrador else 'Versión definitiva'


# ---------------------------------------------------------------- DOCX

def _campo(parrafo, instruccion):
    """Inserta un campo de Word (PAGE para el número de página, TOC para el índice)."""
    for tipo, texto in (('begin', None), (None, instruccion), ('separate', None), (None, None), ('end', None)):
        run = parrafo.add_run()  # cada parte del campo va en su propio run, como lo guarda Word
        if tipo:
            elemento = OxmlElement('w:fldChar')
            elemento.set(qn('w:fldCharType'), tipo)
            run._r.append(elemento)
        elif texto:
            elemento = OxmlElement('w:instrText')
            elemento.set(qn('xml:space'), 'preserve')
            elemento.text = texto
            run._r.append(elemento)
        else:  # lo que se ve hasta que Word actualiza el campo
            run.text = 'Actualiza el índice (clic derecho → Actualizar campos).' if 'TOC' in instruccion else '1'


def _tabla_docx(word, encabezados, filas, anchos=None):
    tabla = word.add_table(rows=1, cols=len(encabezados))
    tabla.style = 'Table Grid'
    for celda, texto in zip(tabla.rows[0].cells, encabezados):
        celda.text = ''
        celda.paragraphs[0].add_run(texto).bold = True
    for fila in filas:
        for celda, texto in zip(tabla.add_row().cells, fila):
            celda.text = str(texto)
    if anchos:  # 17 cm de ancho útil repartidos según los pesos
        for columna, peso in zip(tabla.columns, anchos):
            for celda in columna.cells:
                celda.width = Cm(17 * peso / sum(anchos))
    word.add_paragraph()


def _ficha_docx(word, bloque):
    """Ficha del requisito (ISO/IEC/IEEE 29148, 5.2.8): código y enunciado arriba, atributos debajo."""
    tabla = word.add_table(rows=2 + len(bloque.atributos), cols=2)
    tabla.style = 'Table Grid'
    cabecera = tabla.rows[0].cells[0].merge(tabla.rows[0].cells[1])
    cabecera.text = ''
    cabecera.paragraphs[0].add_run(bloque.codigo).bold = True
    for fila, (atributo, valor) in zip(tabla.rows[1:], [['Enunciado', bloque.enunciado], *bloque.atributos]):
        etiqueta, contenido = fila.cells
        etiqueta.text, contenido.text = '', str(valor)
        etiqueta.paragraphs[0].add_run(atributo).bold = True
        for celda in fila.cells:
            for parrafo in celda.paragraphs:
                for r in parrafo.runs:
                    r.font.size = Pt(9.5)
        etiqueta.width, contenido.width = Cm(4.2), Cm(12.8)
    word.add_paragraph()


def exportar_docx(documento):
    word = DocumentoWord()
    estilo = word.styles['Normal']
    estilo.font.name = 'Calibri'
    estilo.font.size = Pt(11)
    # Word actualiza el índice al abrir el archivo
    actualizar = OxmlElement('w:updateFields')
    actualizar.set(qn('w:val'), 'true')
    word.settings.element.append(actualizar)

    # Portada
    for texto, tamano, negrita in (('ESPECIFICACIÓN DE REQUISITOS DE SOFTWARE', 12, False),
                                   (documento.titulo, 24, True),
                                   (documento.cliente, 13, False),
                                   (f'Código del proyecto: {documento.codigo}', 11, False),
                                   (f'Versión {documento.version} · {_estado(documento)} · {documento.fecha}', 11, False),
                                   (ESTANDAR, 10, False)):
        p = word.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(texto)
        run.font.size, run.bold = Pt(tamano), negrita
        if negrita:
            run.font.color.rgb = RGBColor(*COLOR_PRIMARIO)
    if documento.es_borrador:
        p = word.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run('BORRADOR · contiene requisitos sin aprobar')
        run.bold, run.font.color.rgb = True, RGBColor(0xC0, 0x39, 0x2B)
    word.add_page_break()

    pie = word.sections[0].footer.paragraphs[0]
    pie.text = f'SRS · {documento.titulo} · v{documento.version} · Página '
    _campo(pie, 'PAGE')

    # Preliminares
    word.add_heading('Control de versiones', level=1)
    _tabla_docx(word, HISTORIAL[0], documento.historial, HISTORIAL[1])
    word.add_heading('Firmas', level=1)
    if documento.firmas:
        _tabla_docx(word, FIRMAS[0], documento.firmas, FIRMAS[1])
    else:
        word.add_paragraph('Las firmas se registran en Trazia sobre la versión definitiva del documento.')
    word.add_heading('Índice', level=1)
    _campo(word.add_paragraph(), 'TOC \\o "1-3" \\h \\z \\u')
    word.add_page_break()

    for seccion, bloque, numero in numerar(documento):
        if bloque is None:
            word.add_heading(f'{numero} {seccion.titulo}', level=1)
        elif bloque.tipo == 'subtitulo':
            word.add_heading(f'{numero} {bloque.texto}', level=bloque.nivel)
        elif bloque.tipo == 'parrafo':
            word.add_paragraph(bloque.texto)
        elif bloque.tipo == 'lista':
            for elemento in bloque.elementos:
                word.add_paragraph(elemento, style='List Bullet')
        elif bloque.tipo == 'requisito' and bloque.atributos:
            _ficha_docx(word, bloque)
        elif bloque.tipo == 'requisito':  # versiones generadas antes de la ficha
            p = word.add_paragraph()
            p.add_run(f'{bloque.codigo}  ').bold = True
            p.add_run(bloque.enunciado)
            detalle = word.add_paragraph().add_run(bloque.detalles)
            detalle.italic, detalle.font.size = True, Pt(9)
        elif bloque.tipo == 'tabla':
            _tabla_docx(word, bloque.encabezados, bloque.filas, bloque.anchos)

    salida = io.BytesIO()
    word.save(salida)
    return salida.getvalue()


# ---------------------------------------------------------------- PDF

def _fuente():
    """Usa Arial de Windows si existe (admite «», ≤, –); si no, Helvetica."""
    carpeta = Path('C:/Windows/Fonts')
    archivos = {'Texto': 'arial.ttf', 'Texto-Negrita': 'arialbd.ttf', 'Texto-Cursiva': 'ariali.ttf'}
    if all((carpeta / a).exists() for a in archivos.values()):
        if 'Texto' not in pdfmetrics.getRegisteredFontNames():
            for nombre, archivo in archivos.items():
                pdfmetrics.registerFont(TTFont(nombre, str(carpeta / archivo)))
            pdfmetrics.registerFontFamily('Texto', normal='Texto', bold='Texto-Negrita',
                                          italic='Texto-Cursiva', boldItalic='Texto-Negrita')
        return 'Texto', 'Texto-Negrita', 'Texto-Cursiva'
    return 'Helvetica', 'Helvetica-Bold', 'Helvetica-Oblique'


class _PlantillaPdf(SimpleDocTemplate):
    """Avisa al índice cada vez que dibuja un título (h1, h2, h3)."""

    def afterFlowable(self, flowable):
        nivel = getattr(flowable, 'nivel_indice', None)
        if nivel is not None:
            self.notify('TOCEntry', (nivel, flowable.getPlainText(), self.page))


def _qr(texto, tamano=3.2 * cm):
    widget = QrCodeWidget(texto)
    x1, y1, x2, y2 = widget.getBounds()
    dibujo = Drawing(tamano, tamano, transform=[tamano / (x2 - x1), 0, 0, tamano / (y2 - y1), 0, 0])
    dibujo.add(widget)
    return dibujo


def exportar_pdf(documento):
    normal, negrita, cursiva = _fuente()
    base = getSampleStyleSheet()
    azul = colors.Color(*(c / 255 for c in COLOR_PRIMARIO))
    estilos = {
        'cuerpo': ParagraphStyle('cuerpo', parent=base['BodyText'], fontName=normal, fontSize=10, leading=14),
        'h1': ParagraphStyle('h1', parent=base['Heading1'], fontName=negrita, fontSize=15, textColor=azul,
                             spaceBefore=12),
        'h2': ParagraphStyle('h2', parent=base['Heading2'], fontName=negrita, fontSize=12, spaceBefore=8),
        'h3': ParagraphStyle('h3', parent=base['Heading3'], fontName=negrita, fontSize=10.5, spaceBefore=6),
        'detalle': ParagraphStyle('detalle', fontName=cursiva, fontSize=8.5, leading=11,
                                  textColor=colors.HexColor('#555555')),
        'celda': ParagraphStyle('celda', fontName=normal, fontSize=8.5, leading=11),
        'portada': ParagraphStyle('portada', fontName=normal, fontSize=12, alignment=TA_CENTER, leading=18),
        'titulo': ParagraphStyle('titulo', fontName=negrita, fontSize=24, alignment=TA_CENTER, leading=30,
                                 textColor=azul),
    }
    e = lambda texto: escape(str(texto))  # noqa: E731  (reportlab interpreta < y & como marcado)

    def titulo(texto, nivel):
        """Título que entra en el índice (nivel 0 = sección, 1 = apartado, 2 = sub-apartado)."""
        p = Paragraph(e(texto), estilos[f'h{nivel + 1}'])
        p.nivel_indice = nivel
        return p

    def tabla(encabezados, filas, anchos=None):
        datos = [[Paragraph(f'<b>{e(x)}</b>', estilos['celda']) for x in encabezados]]
        datos += [[Paragraph(e(x), estilos['celda']) for x in fila] for fila in filas]
        ancho_util = A4[0] - 4 * cm
        anchos = ([ancho_util * w / sum(anchos) for w in anchos] if anchos
                  else [ancho_util / len(encabezados)] * len(encabezados))
        t = Table(datos, colWidths=anchos, repeatRows=1, hAlign='LEFT')
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#BBBBBB')),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E8EEF5')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        return [t, Spacer(1, 8)]

    def ficha(bloque):
        """Ficha del requisito (ISO/IEC/IEEE 29148, 5.2.8): código y enunciado arriba, atributos debajo."""
        codigo = ParagraphStyle('ficha_codigo', parent=estilos['celda'], fontName=negrita, fontSize=10)
        datos = [[Paragraph(e(bloque.codigo), codigo), '']]
        datos += [[Paragraph(f'<b>{e(atributo)}</b>', estilos['celda']), Paragraph(e(valor), estilos['celda'])]
                  for atributo, valor in [['Enunciado', bloque.enunciado], *bloque.atributos]]
        ancho_util = A4[0] - 4 * cm
        t = Table(datos, colWidths=[ancho_util * 0.25, ancho_util * 0.75], hAlign='LEFT')
        t.setStyle(TableStyle([
            ('SPAN', (0, 0), (1, 0)),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#BBBBBB')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        return [KeepTogether([t]), Spacer(1, 8)]

    # Portada
    historia = [Spacer(1, 5 * cm),
                Paragraph('ESPECIFICACIÓN DE REQUISITOS DE SOFTWARE', estilos['portada']), Spacer(1, 0.4 * cm),
                Paragraph(e(documento.titulo), estilos['titulo']), Spacer(1, 0.4 * cm),
                Paragraph(e(documento.cliente), estilos['portada']),
                Paragraph(f'Código del proyecto: {e(documento.codigo)}', estilos['portada']),
                Paragraph(f'Versión {e(documento.version)} · {_estado(documento)} · {documento.fecha}',
                          estilos['portada']),
                Paragraph(e(ESTANDAR), estilos['portada'])]
    if documento.es_borrador:
        historia.append(Paragraph('<font color="#C0392B"><b>BORRADOR · contiene requisitos sin aprobar</b></font>',
                                  estilos['portada']))
    if documento.verificacion:
        historia.append(Paragraph(f'<b>Documento firmado</b> · código de verificación '
                                  f'{e(documento.verificacion["codigo"])}', estilos['portada']))
    historia.append(PageBreak())

    # Preliminares: control de versiones, firmas e índice
    historia.append(Paragraph('Control de versiones', estilos['h1']))
    historia += tabla(HISTORIAL[0], documento.historial, HISTORIAL[1])
    historia.append(Paragraph('Firmas', estilos['h1']))
    if documento.firmas:
        historia += tabla(FIRMAS[0], documento.firmas, FIRMAS[1])
    else:
        historia.append(Paragraph('Las firmas se registran en Trazia sobre la versión definitiva del documento.',
                                  estilos['cuerpo']))
    historia.append(Paragraph('Índice', estilos['h1']))
    indice = TableOfContents()
    indice.levelStyles = [
        ParagraphStyle('i1', fontName=negrita, fontSize=10, leftIndent=0, leading=15),
        ParagraphStyle('i2', fontName=normal, fontSize=9.5, leftIndent=14, leading=13),
        ParagraphStyle('i3', fontName=normal, fontSize=9, leftIndent=28, leading=12),
    ]
    historia += [indice, PageBreak()]

    for seccion, bloque, numero in numerar(documento):
        if bloque is None:
            historia.append(titulo(f'{numero} {seccion.titulo}', 0))
        elif bloque.tipo == 'subtitulo':
            historia.append(titulo(f'{numero} {bloque.texto}', bloque.nivel - 1))
        elif bloque.tipo == 'parrafo':
            historia.append(Paragraph(e(bloque.texto), estilos['cuerpo']))
        elif bloque.tipo == 'lista':
            historia.append(ListFlowable([ListItem(Paragraph(e(x), estilos['cuerpo'])) for x in bloque.elementos],
                                         bulletType='bullet', leftIndent=14))
        elif bloque.tipo == 'requisito' and bloque.atributos:
            historia += ficha(bloque)
        elif bloque.tipo == 'requisito':  # versiones generadas antes de la ficha
            historia.append(KeepTogether([
                Paragraph(f'<b>{e(bloque.codigo)}</b>  {e(bloque.enunciado)}', estilos['cuerpo']),
                Paragraph(e(bloque.detalles), estilos['detalle']), Spacer(1, 6)]))
        elif bloque.tipo == 'tabla':
            historia += tabla(bloque.encabezados, bloque.filas, bloque.anchos)

    # Constancia de verificación del PDF firmado
    if documento.verificacion:
        v = documento.verificacion
        texto = [Paragraph('Constancia de firma y verificación', estilos['h2']),
                 Paragraph(f'Código de verificación: <b>{e(v["codigo"])}</b>', estilos['cuerpo']),
                 Paragraph(f'Huella SHA-256 del documento firmado (PDF original de la versión): '
                           f'<font face="Courier" size="7.5">{e(v["hash"])}</font>', estilos['cuerpo'])]
        if v.get('url'):
            texto.append(Paragraph(f'Verifique la autenticidad y las firmas en: {e(v["url"])}', estilos['cuerpo']))
        celdas = [[texto, _qr(v['url'] or v['codigo'])]]
        constancia = Table(celdas, colWidths=[A4[0] - 4 * cm - 3.6 * cm, 3.6 * cm], hAlign='LEFT')
        constancia.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.6, azul), ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
        historia += [Spacer(1, 12), KeepTogether([constancia])]

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont(normal, 8)
        canvas.setFillColor(colors.grey)
        izquierda = f'SRS · {documento.titulo} · v{documento.version}'
        if documento.verificacion:
            izquierda += f' · Firmado · código {documento.verificacion["codigo"]}'
        canvas.drawString(2 * cm, 1.2 * cm, izquierda)
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f'Página {doc.page}')
        if documento.es_borrador:  # marca de agua
            canvas.setFont(negrita, 60)
            canvas.setFillColor(colors.Color(0.85, 0.2, 0.2, alpha=0.08))
            canvas.translate(A4[0] / 2, A4[1] / 2)
            canvas.rotate(45)
            canvas.drawCentredString(0, 0, 'BORRADOR')
        canvas.restoreState()

    salida = io.BytesIO()
    plantilla = _PlantillaPdf(salida, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm,
                              bottomMargin=2 * cm, title=f'SRS {documento.titulo}', author='Trazia',
                              subject=ESTANDAR, invariant=True)
    # Dos pasadas: la primera calcula las páginas del índice, la segunda lo dibuja
    plantilla.multiBuild(historia, onFirstPage=pie, onLaterPages=pie)
    return salida.getvalue()
