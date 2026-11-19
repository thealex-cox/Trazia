"""
Generador mínimo de hojas de cálculo Excel (.xlsx, Office Open XML) sin dependencias.

Un .xlsx es un ZIP con unos pocos XML. Este módulo escribe lo justo para un informe tabular:
varias hojas, encabezado destacado y fijo, filtros, anchos de columna, ajuste de texto,
números y fechas. Las celdas de texto van en línea (inlineStr), sin tabla de cadenas compartidas.

    libro = Libro()
    hoja = libro.hoja('Requisitos', columnas=[('ID', 10), ('Enunciado', 60, 'ajustar')])
    hoja.fila(['RF-001', 'El sistema deberá...'])
    contenido = libro.guardar()   # bytes, listos para un HttpResponse

Tipos de celda: str -> texto; int/float -> número; datetime/date -> fecha (formato dd/mm/aaaa [hh:mm]);
None -> vacía. Un texto que empieza con «=» se guarda como texto, nunca como fórmula.
"""

import io
import re
import zipfile
from datetime import date, datetime, timezone
from xml.sax.saxutils import escape

TIPO_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
_ILEGALES = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]')  # caracteres que XML 1.0 no admite
_NOMBRE_HOJA = re.compile(r'[\[\]:*?/\\]')
_EPOCA = datetime(1899, 12, 30)  # día 0 del sistema de fechas de Excel

# Índices de estilo (cellXfs en styles.xml)
NORMAL, ENCABEZADO, AJUSTAR, FECHA, FECHA_HORA = range(5)
_ESTILO_COLUMNA = {'': NORMAL, 'ajustar': AJUSTAR}


def _texto(valor):
    return escape(_ILEGALES.sub('', str(valor)), {'"': '&quot;'})


def _columna(n):
    """0 -> A, 25 -> Z, 26 -> AA."""
    letras = ''
    n += 1
    while n:
        n, resto = divmod(n - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


class Hoja:
    def __init__(self, nombre, columnas):
        nombre = _NOMBRE_HOJA.sub(' ', nombre).strip()[:31] or 'Hoja'
        self.nombre = nombre
        self.columnas = [(c[0], c[1] if len(c) > 1 else 14, c[2] if len(c) > 2 else '') for c in columnas]
        self.filas = []

    def fila(self, valores):
        self.filas.append(list(valores))

    def _celda(self, ref, valor, estilo):
        if valor is None or valor == '':
            return f'<c r="{ref}" s="{estilo}"/>' if estilo else ''
        if isinstance(valor, bool):
            valor = 'Sí' if valor else 'No'
        if isinstance(valor, (int, float)):
            return f'<c r="{ref}" s="{estilo}"><v>{valor}</v></c>'
        if isinstance(valor, datetime):
            if valor.tzinfo is not None:
                from django.utils import timezone as dj_timezone
                valor = dj_timezone.localtime(valor).replace(tzinfo=None)
            dias = (valor - _EPOCA).total_seconds() / 86400
            return f'<c r="{ref}" s="{FECHA_HORA}"><v>{dias:.6f}</v></c>'
        if isinstance(valor, date):
            return f'<c r="{ref}" s="{FECHA}"><v>{(valor - _EPOCA.date()).days}</v></c>'
        return f'<c r="{ref}" t="inlineStr" s="{estilo}"><is><t xml:space="preserve">{_texto(valor)}</t></is></c>'

    def xml(self):
        n_cols = len(self.columnas)
        ultima = _columna(n_cols - 1)
        anchos = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{ancho}" customWidth="1"/>'
                         for i, (_, ancho, _) in enumerate(self.columnas))
        filas = ['<row r="1">' + ''.join(self._celda(f'{_columna(i)}1', titulo, ENCABEZADO)
                                         for i, (titulo, _, _) in enumerate(self.columnas)) + '</row>']
        for n, valores in enumerate(self.filas, start=2):
            celdas = ''.join(self._celda(f'{_columna(i)}{n}', v, _ESTILO_COLUMNA.get(self.columnas[i][2], NORMAL))
                             for i, v in enumerate(valores[:n_cols]))
            filas.append(f'<row r="{n}">{celdas}</row>')
        filtro = f'<autoFilter ref="A1:{ultima}{len(self.filas) + 1}"/>' if self.filas else ''
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetViews><sheetView workbookViewId="0">'
                '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
                '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/></sheetView></sheetViews>'
                '<sheetFormatPr defaultRowHeight="15"/>'
                f'<cols>{anchos}</cols><sheetData>{"".join(filas)}</sheetData>{filtro}'
                '<pageMargins left="0.5" right="0.5" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
                '</worksheet>')


_ESTILOS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/>'
    '<numFmt numFmtId="165" formatCode="dd/mm/yyyy hh:mm"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FF10A37F"/><bgColor indexed="64"/></patternFill></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="5">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"><alignment vertical="top"/></xf>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1">'
    '<alignment vertical="center" wrapText="1"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1">'
    '<alignment vertical="top" wrapText="1"/></xf>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"><alignment vertical="top"/></xf>'
    '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"><alignment vertical="top"/></xf>'
    '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    '</styleSheet>'
)


class Libro:
    def __init__(self, titulo='', autor='Trazia'):
        self.hojas = []
        self.titulo, self.autor = titulo, autor

    def hoja(self, nombre, columnas):
        hoja = Hoja(nombre, columnas)
        usados = {h.nombre for h in self.hojas}
        base, i = hoja.nombre, 2
        while hoja.nombre in usados:  # Excel no admite dos hojas con el mismo nombre
            hoja.nombre = f'{base[:28]} {i}'
            i += 1
        self.hojas.append(hoja)
        return hoja

    def guardar(self):
        hojas = self.hojas or [Hoja('Hoja', [('', 10)])]
        ahora = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        tipos = ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/'
                        f'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                        for i in range(1, len(hojas) + 1))
        archivos = {
            '[Content_Types].xml':
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/styles.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                '<Override PartName="/docProps/core.xml" '
                'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                f'{tipos}</Types>',
            '_rels/.rels':
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                'relationships/officeDocument" Target="xl/workbook.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/'
                'metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
            'docProps/core.xml':
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
                'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                f'<dc:title>{_texto(self.titulo)}</dc:title><dc:creator>{_texto(self.autor)}</dc:creator>'
                f'<dcterms:created xsi:type="dcterms:W3CDTF">{ahora}</dcterms:created></cp:coreProperties>',
            'xl/workbook.xml':
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                + ''.join(f'<sheet name="{_texto(h.nombre)}" sheetId="{i}" r:id="rId{i}"/>'
                          for i, h in enumerate(hojas, start=1))
                + '</sheets></workbook>',
            'xl/_rels/workbook.xml.rels':
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                          f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                          for i in range(1, len(hojas) + 1))
                + f'<Relationship Id="rId{len(hojas) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/'
                  '2006/relationships/styles" Target="styles.xml"/></Relationships>',
            'xl/styles.xml': _ESTILOS,
        }
        for i, h in enumerate(hojas, start=1):
            archivos[f'xl/worksheets/sheet{i}.xml'] = h.xml()
        salida = io.BytesIO()
        with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as z:
            for nombre, contenido in archivos.items():
                z.writestr(nombre, contenido)
        return salida.getvalue()
