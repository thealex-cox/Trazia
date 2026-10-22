"""
Utilidades para el texto de origen: decodificar archivos, limpiar el texto y
estimar el idioma. No dependen de Django, así que se pueden probar por separado.
"""

import re

# Palabras muy frecuentes de cada idioma. Contar cuántas aparecen es una forma
# simple (y suficiente aquí) de distinguir español de inglés.
PALABRAS_ES = set('''
de la que el en y a los se del las un por con no una su para es al lo como más pero sus le ya o
este sí porque esta entre cuando muy sin sobre también me hasta hay donde quien desde todo nos
durante todos uno les ni contra otros ese eso ante ellos esto antes algunos qué unos yo otro
otras otra él tanto esa estos mucho quienes nada muchos cual poco ella estar estas algunas algo
nosotros deberá debe puede sistema usuario pueda tiene tienen sea será
'''.split())

PALABRAS_EN = set('''
the of and to in is that it for on with as was are be this have by not you at from or an they
we he she which will would there their what so if about who can should must shall system user
'''.split())

MIN_CARACTERES = 20
MIN_PALABRAS_PARA_IDIOMA = 15


def decodificar(datos: bytes) -> str:
    """Convierte los bytes de un archivo a texto. Prueba UTF-8 (con o sin BOM) y luego Latin-1."""
    for codificacion in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            return datos.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return datos.decode('utf-8', errors='replace')  # latin-1 nunca falla; esto es solo por seguridad


def limpiar(texto: str) -> str:
    """Unifica saltos de línea, quita espacios sobrantes al final de cada línea y líneas vacías repetidas."""
    texto = texto.replace('\r\n', '\n').replace('\r', '\n').replace('﻿', '')
    texto = '\n'.join(linea.rstrip() for linea in texto.split('\n'))
    texto = re.sub(r'\n{3,}', '\n\n', texto)
    return texto.strip()


def palabras(texto: str) -> list[str]:
    return re.findall(r'[a-záéíóúüñ]+', texto.lower())


def detectar_idioma(texto: str) -> str:
    """
    Devuelve 'es', 'en' o '' (no se puede saber, p. ej. texto muy corto).
    Compara cuántas palabras frecuentes de cada idioma contiene el texto.
    """
    lista = palabras(texto)
    if len(lista) < MIN_PALABRAS_PARA_IDIOMA:
        return ''
    es = sum(1 for p in lista if p in PALABRAS_ES)
    en = sum(1 for p in lista if p in PALABRAS_EN)
    if es == en == 0:
        return ''
    return 'es' if es >= en else 'en'


def estadisticas(texto: str) -> dict:
    return {'caracteres': len(texto), 'palabras': len(texto.split())}
