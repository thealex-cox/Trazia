"""
Dibuja un srs.Documento en DOCX (python-docx) y en PDF (reportlab).
Ambas funciones devuelven los bytes del archivo.
"""

import io
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document as DocumentoWord
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

COLOR_PRIMARIO = (0x1F, 0x4E, 0x79)
ESTANDAR = 'Conforme a ISO/IEC/IEEE 29148:2018'


def _numerar(documento):
    """Recorre el documento devolviendo (seccion, bloque, numero_subtitulo) para numerar 3.1, 3.2..."""
    for seccion in documento.secciones:
        sub = 0
        yield seccion, None, None
        for bloque in seccion.bloques:
            if bloque.tipo == 'subtitulo':
                sub += 1
            yield seccion, bloque, f'{seccion.numero}.{sub}'


# ---------------------------------------------------------------- DOCX

def _campo_pagina(parrafo):
    """Inserta el número de página (campo PAGE de Word)."""
    run = parrafo.add_run()
    for tipo, texto in (('begin', None), (None, 'PAGE'), ('end', None)):
        if tipo:
            elemento = OxmlElement('w:fldChar')
            elemento.set(qn('w:fldCharType'), tipo)
        else:
            elemento = OxmlElement('w:instrText')
            elemento.set(qn('xml:space'), 'preserve')
            elemento.text = texto
        run._r.append(elemento)


def exportar_docx(documento):
    word = DocumentoWord()
    estilo = word.styles['Normal']
    estilo.font.name = 'Calibri'
    estilo.font.size = Pt(11)

    # Portada
    for texto, tamano, negrita in (('ESPECIFICACIÓN DE REQUISITOS DE SOFTWARE', 12, False),
                                   (documento.titulo, 24, True),
                                   (documento.cliente, 13, False),
                                   (f'Versión {documento.version}{" (borrador)" if documento.es_borrador else ""}'
                                    f' · {documento.fecha}', 11, False),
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
    _campo_pagina(pie)

    for seccion, bloque, numero in _numerar(documento):
        if bloque is None:
            word.add_heading(f'{seccion.numero}. {seccion.titulo}', level=1)
        elif bloque.tipo == 'subtitulo':
            word.add_heading(f'{numero} {bloque.texto}', level=2)
        elif bloque.tipo == 'parrafo':
            word.add_paragraph(bloque.texto)
        elif bloque.tipo == 'lista':
            for elemento in bloque.elementos:
                word.add_paragraph(elemento, style='List Bullet')
        elif bloque.tipo == 'requisito':
            p = word.add_paragraph()
            p.add_run(f'{bloque.codigo}  ').bold = True
            p.add_run(bloque.enunciado)
            detalle = word.add_paragraph().add_run(bloque.detalles)
            detalle.italic, detalle.font.size = True, Pt(9)
            for dado, cuando, entonces in bloque.criterios:
                p = word.add_paragraph(style='List Bullet 2')
                for etiqueta, texto in (('Dado ', dado), (', cuando ', cuando), (', entonces ', entonces)):
                    p.add_run(etiqueta).bold = True
                    p.add_run(texto)
        elif bloque.tipo == 'tabla':
            tabla = word.add_table(rows=1, cols=len(bloque.encabezados))
            tabla.style = 'Table Grid'
            for celda, texto in zip(tabla.rows[0].cells, bloque.encabezados):
                celda.text = ''
                celda.paragraphs[0].add_run(texto).bold = True
            for fila in bloque.filas:
                for celda, texto in zip(tabla.add_row().cells, fila):
                    celda.text = str(texto)
            if bloque.anchos:  # 17 cm de ancho útil repartidos según los pesos
                for columna, peso in zip(tabla.columns, bloque.anchos):
                    for celda in columna.cells:
                        celda.width = Cm(17 * peso / sum(bloque.anchos))
            word.add_paragraph()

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


def exportar_pdf(documento):
    normal, negrita, cursiva = _fuente()
    base = getSampleStyleSheet()
    azul = colors.Color(*(c / 255 for c in COLOR_PRIMARIO))
    estilos = {
        'cuerpo': ParagraphStyle('cuerpo', parent=base['BodyText'], fontName=normal, fontSize=10, leading=14),
        'h1': ParagraphStyle('h1', parent=base['Heading1'], fontName=negrita, fontSize=15, textColor=azul,
                             spaceBefore=12),
        'h2': ParagraphStyle('h2', parent=base['Heading2'], fontName=negrita, fontSize=12, spaceBefore=8),
        'detalle': ParagraphStyle('detalle', fontName=cursiva, fontSize=8.5, leading=11,
                                  textColor=colors.HexColor('#555555')),
        'celda': ParagraphStyle('celda', fontName=normal, fontSize=8.5, leading=11),
        'portada': ParagraphStyle('portada', fontName=normal, fontSize=12, alignment=TA_CENTER, leading=18),
        'titulo': ParagraphStyle('titulo', fontName=negrita, fontSize=24, alignment=TA_CENTER, leading=30,
                                 textColor=azul),
    }
    e = lambda texto: escape(str(texto))  # noqa: E731  (reportlab interpreta < y & como marcado)

    historia = [Spacer(1, 6 * cm),
                Paragraph('ESPECIFICACIÓN DE REQUISITOS DE SOFTWARE', estilos['portada']), Spacer(1, 0.4 * cm),
                Paragraph(e(documento.titulo), estilos['titulo']), Spacer(1, 0.4 * cm),
                Paragraph(e(documento.cliente), estilos['portada']),
                Paragraph(f'Versión {e(documento.version)}{" (borrador)" if documento.es_borrador else ""}'
                          f' · {documento.fecha}', estilos['portada']),
                Paragraph(ESTANDAR, estilos['portada'])]
    if documento.es_borrador:
        historia.append(Paragraph('<font color="#C0392B"><b>BORRADOR · contiene requisitos sin aprobar</b></font>',
                                  estilos['portada']))
    historia.append(PageBreak())

    for seccion, bloque, numero in _numerar(documento):
        if bloque is None:
            historia.append(Paragraph(f'{seccion.numero}. {e(seccion.titulo)}', estilos['h1']))
        elif bloque.tipo == 'subtitulo':
            historia.append(Paragraph(f'{numero} {e(bloque.texto)}', estilos['h2']))
        elif bloque.tipo == 'parrafo':
            historia.append(Paragraph(e(bloque.texto), estilos['cuerpo']))
        elif bloque.tipo == 'lista':
            historia.append(ListFlowable([ListItem(Paragraph(e(x), estilos['cuerpo'])) for x in bloque.elementos],
                                         bulletType='bullet', leftIndent=14))
        elif bloque.tipo == 'requisito':
            partes = [Paragraph(f'<b>{e(bloque.codigo)}</b>  {e(bloque.enunciado)}', estilos['cuerpo']),
                      Paragraph(e(bloque.detalles), estilos['detalle'])]
            partes += [Paragraph(f'• <b>Dado</b> {e(d)}, <b>cuando</b> {e(c)}, <b>entonces</b> {e(t)}',
                                 ParagraphStyle('gwt', parent=estilos['celda'], leftIndent=12))
                       for d, c, t in bloque.criterios]
            historia.append(KeepTogether(partes + [Spacer(1, 6)]))
        elif bloque.tipo == 'tabla':
            datos = [[Paragraph(f'<b>{e(x)}</b>', estilos['celda']) for x in bloque.encabezados]]
            datos += [[Paragraph(e(x), estilos['celda']) for x in fila] for fila in bloque.filas]
            ancho_util = A4[0] - 4 * cm
            anchos = ([ancho_util * w / sum(bloque.anchos) for w in bloque.anchos] if bloque.anchos
                      else [ancho_util / len(bloque.encabezados)] * len(bloque.encabezados))
            tabla = Table(datos, colWidths=anchos, repeatRows=1, hAlign='LEFT')
            tabla.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#BBBBBB')),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E8EEF5')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ]))
            historia += [tabla, Spacer(1, 8)]

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont(normal, 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(2 * cm, 1.2 * cm, f'SRS · {documento.titulo} · v{documento.version}')
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f'Página {doc.page}')
        if documento.es_borrador:  # marca de agua
            canvas.setFont(negrita, 60)
            canvas.setFillColor(colors.Color(0.85, 0.2, 0.2, alpha=0.08))
            canvas.translate(A4[0] / 2, A4[1] / 2)
            canvas.rotate(45)
            canvas.drawCentredString(0, 0, 'BORRADOR')
        canvas.restoreState()

    salida = io.BytesIO()
    SimpleDocTemplate(salida, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm,
                      bottomMargin=2 * cm, title=f'SRS {documento.titulo}',
                      author='Trazia').build(historia, onFirstPage=pie, onLaterPages=pie)
    return salida.getvalue()
