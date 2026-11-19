"""
Pruebas del tema oscuro y de accesibilidad básica (WCAG): campos con nombre, imágenes con alt,
botones de solo ícono con nombre, enlace para saltar al contenido y tema antes de pintar.

Ejecutar:  python manage.py test apps.core.tests_accesibilidad
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.cuentas.roles import ANALISTA
from apps.proyectos.tests import crear_usuario

PLANTILLAS = [p for p in (Path(settings.BASE_DIR) / 'templates').rglob('*.html') if 'correos' not in p.parts]


class PlantillasAccesiblesTests(SimpleTestCase):
    """Revisión estática: si alguien agrega un campo o un botón sin nombre, la prueba lo señala."""

    def test_todo_campo_tiene_nombre_accesible(self):
        campo = re.compile(r'<(input|select|textarea)\b([^>]*)>', re.S)
        sin_nombre = []
        for p in PLANTILLAS:
            texto = p.read_text(encoding='utf-8')
            etiquetados = set(re.findall(r'for="([^"]+)"', texto))
            for m in campo.finditer(texto):
                atributos = m.group(2)
                if re.search(r'type="(hidden|submit|button)"', atributos) or 'aria-label' in atributos:
                    continue
                id_campo = re.search(r'\bid="([^"]+)"', atributos)
                if not (id_campo and id_campo.group(1) in etiquetados):
                    sin_nombre.append(f'{p.name}:{texto[:m.start()].count(chr(10)) + 1}')
        self.assertEqual(sin_nombre, [], 'Campos sin <label for> ni aria-label')

    def test_toda_imagen_tiene_alt(self):
        sin_alt = [f'{p.name}:{t[:m.start()].count(chr(10)) + 1}' for p in PLANTILLAS
                   for t in [p.read_text(encoding='utf-8')] for m in re.finditer(r'<img\b(?![^>]*\balt=)[^>]*>', t)]
        self.assertEqual(sin_alt, [])

    def test_botones_de_solo_icono_tienen_nombre(self):
        solo_icono = re.compile(r'<(button|a)\b([^>]*)>\s*<i class="bi [^"]*"[^>]*></i>\s*</\1>', re.S)
        sin_nombre = [f'{p.name}:{t[:m.start()].count(chr(10)) + 1}' for p in PLANTILLAS
                      for t in [p.read_text(encoding='utf-8')] for m in solo_icono.finditer(t)
                      if 'aria-label' not in m.group(2) and 'title=' not in m.group(2)]
        self.assertEqual(sin_nombre, [])


class TemaYNavegacionTests(TestCase):

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'

    def test_las_paginas_aplican_el_tema_antes_de_pintar(self):
        for pagina in (self.client.get(reverse('cuentas:login')), self.client.get(reverse('core:dashboard'))):
            html = pagina.content.decode()
            self.assertIn("localStorage.getItem('trazia-tema')", html)
            self.assertLess(html.index('trazia-tema'), html.index('css/app.css'))  # antes del CSS: sin destello
            self.assertIn('css/tema.css', html)

    def test_con_sesion_hay_selector_de_tema_y_salto_al_contenido(self):
        self.client.force_login(crear_usuario('analista', ANALISTA, 'Daniela'))
        pagina = self.client.get(reverse('core:dashboard'))
        self.assertContains(pagina, 'href="#contenido" class="saltar-contenido"')
        self.assertContains(pagina, 'id="contenido" tabindex="-1"')
        for tema in ('claro', 'oscuro', 'sistema'):
            self.assertContains(pagina, f'data-tema="{tema}"')
        self.assertContains(pagina, 'aria-label="Menú principal"')
        self.assertContains(pagina, 'aria-label="Menú de tu cuenta: Daniela"')


class ZonasClarasTests(SimpleTestCase):
    """La vista previa del SRS es una hoja impresa: en modo oscuro debe seguir clara y legible."""

    def test_la_vista_previa_del_srs_es_una_zona_clara(self):
        srs = (Path(settings.BASE_DIR) / 'templates/documentos/srs.html').read_text(encoding='utf-8')
        self.assertIn('class="doc-preview mb-3" data-bs-theme="light"', srs)

    def test_los_tokens_claros_se_restablecen_en_las_zonas_claras(self):
        css = (Path(settings.BASE_DIR) / 'static/css/app.css').read_text(encoding='utf-8')
        bloque = css[:css.index('{', css.index(':root'))]
        self.assertIn('[data-bs-theme="light"]', bloque)  # los tokens de Trazia, no solo los de Bootstrap
        self.assertIn('.doc-preview { background: #fff; color: var(--text);', css)
