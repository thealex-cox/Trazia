"""HEALTHCHECK de Docker: consulta /salud/ con el primer host permitido (ALLOWED_HOSTS)."""
import os
import sys
import urllib.request

host = (os.getenv('ALLOWED_HOSTS', 'localhost').split(',')[0].strip() or 'localhost').lstrip('.')
peticion = urllib.request.Request(f"http://127.0.0.1:{os.getenv('PORT', '8000')}/salud/", headers={'Host': host})
try:
    with urllib.request.urlopen(peticion, timeout=5) as respuesta:
        sys.exit(0 if respuesta.status == 200 else 1)
except Exception:
    sys.exit(1)
