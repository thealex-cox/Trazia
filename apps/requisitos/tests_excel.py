"""
Pruebas de la exportación de requisitos a Excel (apps/core/xlsx.py y requisitos:lista_xlsx).

Ejecutar:  python manage.py test apps.requisitos.tests_excel
"""

import io
import zipfile
from datetime import datetime
from xml.etree import ElementTree

from django.test import SimpleTestCase
from django.urls import reverse

from apps.core.models import RegistroActividad
from apps.core.xlsx import Libro

from .tests import BaseRequisitos

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def leer(contenido):
    """{nombre de hoja: [[valores de cada fila]]} leyendo el .xlsx como lo haría Excel."""
    z = zipfile.ZipFile(io.BytesIO(contenido))
    for nombre in z.namelist():  # todo XML del paquete debe estar bien formado
        ElementTree.fromstring(z.read(nombre))
    libro = ElementTree.fromstring(z.read('xl/workbook.xml'))
    hojas = {}
    for i, hoja in enumerate(libro.findall('m:sheets/m:sheet', NS), start=1):
        datos = ElementTree.fromstring(z.read(f'xl/worksheets/sheet{i}.xml'))
        filas = []
        for fila in datos.findall('m:sheetData/m:row', NS):
            valores = []
            for celda in fila.findall('m:c', NS):
                texto = celda.find('m:is/m:t', NS)
                numero = celda.find('m:v', NS)
                valores.append(texto.text if texto is not None else (numero.text if numero is not None else ''))
            filas.append(valores)
        hojas[hoja.get('name')] = filas
    return hojas


class GeneradorTests(SimpleTestCase):

    def test_paquete_valido_con_textos_numeros_y_fechas(self):
        libro = Libro('Prueba')
        hoja = libro.hoja('Datos', [('Texto', 20), ('Número', 10), ('Fecha', 15)])
        hoja.fila(['a < b & "c"', 3, datetime(2026, 1, 2, 12, 0)])
        hoja.fila(['=HYPERLINK("http://malo")', 1.5, None])
        hoja.fila(['control\x01raro', 0, ''])
        z = zipfile.ZipFile(io.BytesIO(libro.guardar()))
        self.assertIn('[Content_Types].xml', z.namelist())
        datos = leer(libro.guardar())['Datos']
        self.assertEqual(datos[0], ['Texto', 'Número', 'Fecha'])
        self.assertEqual(datos[1][:2], ['a < b & "c"', '3'])
        self.assertAlmostEqual(float(datos[1][2]), 46024.5)  # 2 de enero de 2026 a mediodía, en días de Excel
        self.assertEqual(datos[2][0], '=HYPERLINK("http://malo")')  # texto, no fórmula
        self.assertNotIn('<f>', z.read('xl/worksheets/sheet1.xml').decode())
        self.assertEqual(datos[3][0], 'controlraro')

    def test_nombres_de_hoja_validos_y_sin_repetir(self):
        libro = Libro()
        libro.hoja('a/b:c*d?', [('x', 5)])
        libro.hoja('a/b:c*d?', [('x', 5)])
        self.assertEqual(list(leer(libro.guardar())), ['a b c d', 'a b c d 2'])


class ExportarRequisitosTests(BaseRequisitos):

    def descargar(self, **filtros):
        respuesta = self.client.get(reverse('requisitos:lista_xlsx', args=[self.proyecto.pk]), filtros)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'],
                         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertIn('PRY-001_requisitos_', respuesta['Content-Disposition'])
        return leer(respuesta.content)

    def test_exporta_requisitos_criterios_e_informacion(self):
        self.preparar()
        hojas = self.descargar()
        self.assertEqual(list(hojas), ['Requisitos', 'Criterios de aceptación', 'Información'])
        requisitos = hojas['Requisitos']
        self.assertEqual(requisitos[0][:5], ['ID', 'Tipo', 'Característica ISO/IEC 25010', 'Patrón EARS', 'Enunciado'])
        self.assertEqual([f[0] for f in requisitos[1:]], ['RF-001', 'RF-002', 'RNF-001'])
        self.assertTrue(all(f[4] and f[4] != '(sin validar)' for f in requisitos[1:]))
        self.assertGreaterEqual(len(hojas['Criterios de aceptación']), 4)  # encabezado + un criterio por requisito
        info = dict((f[0], f[1]) for f in hojas['Información'][1:])
        self.assertEqual(info['Requisitos exportados'], '3')
        self.assertEqual(info['Filtros aplicados'], 'Ninguno: todos los requisitos')
        self.assertTrue(RegistroActividad.objects.filter(accion='exportar_requisitos').exists())

    def test_respeta_los_filtros_de_la_lista(self):
        hojas = self.descargar(tipo='no_funcional')
        self.assertEqual([f[0] for f in hojas['Requisitos'][1:]], ['RNF-001'])
        info = dict((f[0], f[1]) for f in hojas['Información'][1:])
        self.assertEqual(info['Filtros aplicados'], 'Tipo: No funcional')
        self.assertEqual([f[0] for f in self.descargar(q='rf-002')['Requisitos'][1:]], ['RF-002'])

    def test_la_lista_enlaza_al_excel_con_sus_filtros(self):
        pagina = self.client.get(reverse('requisitos:lista', args=[self.proyecto.pk]), {'tipo': 'funcional'})
        self.assertContains(pagina, reverse('requisitos:lista_xlsx', args=[self.proyecto.pk]) + '?tipo=funcional')

    def test_no_exporta_proyectos_ajenos(self):
        from apps.cuentas.roles import ANALISTA
        from apps.proyectos.tests import crear_usuario
        self.client.force_login(crear_usuario('otro', ANALISTA))
        respuesta = self.client.get(reverse('requisitos:lista_xlsx', args=[self.proyecto.pk]))
        self.assertEqual(respuesta.status_code, 404)
