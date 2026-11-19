# Imagen de producción de Trazia: Django + Gunicorn + WhiteNoise.
#   docker compose up -d --build     (ver README, «Despliegue»)
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Estáticos comprimidos y versionados. La clave es solo para este paso: la real llega por el .env al ejecutar.
RUN DEBUG=False SECRET_KEY=solo-para-collectstatic-durante-la-construccion-de-la-imagen-0123456789 \
    python manage.py collectstatic --noinput \
 && useradd --create-home --uid 1000 trazia \
 && mkdir -p /app/media \
 && chown -R trazia:trazia /app/media \
 && chmod +x docker/entrypoint.sh

USER trazia
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=6s --start-period=40s --retries=3 CMD ["python", "docker/salud.py"]
CMD ["docker/entrypoint.sh"]
