"""
Convierte el texto de las respuestas (Markdown sencillo) en HTML seguro para el chat.

Primero se escapa todo el texto, así que nada de lo que escriba Claude o el usuario se ejecuta como HTML.
Después se aplican solo estos formatos: **negrita**, *cursiva* o _cursiva_, `código`, listas con "- " o "1. ",
citas con "> ", títulos con "#" (se muestran en negrita) y enlaces [texto](/ruta/), que solo se aceptan hacia
páginas de la propia plataforma.
"""

import re

from django.utils.html import escape
from django.utils.safestring import mark_safe

# Solo rutas internas: una sola "/" al inicio y sin "\" (el navegador lee "//x" y "/\x" como otro sitio)
ENLACE = re.compile(r'\[([^\]]+)\]\((/(?![/\\])[^)\s\\]*)\)')


def _en_linea(texto):
    texto = re.sub(r'`([^`]+)`', r'<code>\1</code>', texto)
    texto = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', texto)
    texto = re.sub(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])', r'<em>\1</em>', texto)
    texto = re.sub(r'(?<![\w/])_(.+?)_(?!\w)', r'<em>\1</em>', texto)
    return ENLACE.sub(r'<a href="\2">\1</a>', texto)


def a_html(texto):
    bloques, lista, tipo_lista = [], [], None

    def cerrar_lista():
        nonlocal lista, tipo_lista
        if lista:
            bloques.append(f'<{tipo_lista}>' + ''.join(f'<li>{i}</li>' for i in lista) + f'</{tipo_lista}>')
        lista, tipo_lista = [], None

    for linea in escape(texto or '').splitlines():
        limpia = linea.strip()
        vineta = re.match(r'^[-*•]\s+(.*)', limpia)
        numero = re.match(r'^\d+[.)]\s+(.*)', limpia)
        if vineta or numero:
            tipo = 'ul' if vineta else 'ol'
            if tipo_lista and tipo_lista != tipo:
                cerrar_lista()
            tipo_lista = tipo
            lista.append(_en_linea((vineta or numero).group(1)))
            continue
        cerrar_lista()
        if not limpia:
            bloques.append('')
            continue
        titulo = re.match(r'^#{1,6}\s+(.*)', limpia)
        cita = re.match(r'^&gt;\s?(.*)', limpia)  # "> texto" (ya escapado)
        if cita:
            bloques.append(f'<blockquote>{_en_linea(cita.group(1))}</blockquote>')
        else:
            bloques.append(f'<strong>{_en_linea(titulo.group(1))}</strong>' if titulo else _en_linea(limpia))
    cerrar_lista()

    # Las líneas seguidas se unen con <br>; una línea en blanco separa párrafos
    html, parrafo = [], []
    for b in bloques + ['']:
        if b == '' or b.startswith(('<ul>', '<ol>', '<blockquote>')):
            if parrafo:
                html.append('<p>' + '<br>'.join(parrafo) + '</p>')
                parrafo = []
            if b:
                html.append(b)
        else:
            parrafo.append(b)
    return mark_safe(''.join(html))
