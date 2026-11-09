"""
Cifrado de las claves de API que se guardan en la base de datos (modelos de lenguaje).

Usa Fernet (AES + HMAC) con una llave derivada de SECRET_KEY: un respaldo de la base de datos no expone las
claves si no se tiene también el .env. Si SECRET_KEY cambia, las claves guardadas ya no se pueden leer y hay
que volver a escribirlas en Catálogos.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _fernet():
    llave = hashlib.sha256(f'trazia-claves-api:{settings.SECRET_KEY}'.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(llave))


def cifrar(texto):
    return _fernet().encrypt(texto.encode()).decode()


def descifrar(cifrado):
    if not cifrado:
        return ''
    try:
        return _fernet().decrypt(cifrado.encode()).decode()
    except (InvalidToken, ValueError):
        return ''
