"""
Búsqueda sin distinguir tildes: «clinica» encuentra «Clínica» y «nino» encuentra «niño».

patron() convierte lo buscado en una expresión regular que sirve igual en Python (para resaltar)
y en PostgreSQL (filtro __iregex), sin depender de la extensión unaccent.
"""

import re

VARIANTES = {
    'a': 'aáàä', 'e': 'eéèë', 'i': 'iíìï', 'o': 'oóòö', 'u': 'uúùü', 'n': 'nñ',
}
# Cada letra con tilde se busca igual que su letra base
BASE = {v: base for base, grupo in VARIANTES.items() for v in grupo}


def patron(texto):
    partes = []
    for letra in texto.lower():
        base = BASE.get(letra)
        partes.append(f'[{VARIANTES[base]}]' if base else re.escape(letra))
    return ''.join(partes)


def buscar_en(texto, buscado):
    """Primera aparición (match de re) de lo buscado en el texto, sin distinguir mayúsculas ni tildes."""
    if not buscado or not texto:
        return None
    return re.search(patron(buscado), texto, flags=re.IGNORECASE)
