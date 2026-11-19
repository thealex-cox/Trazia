#!/bin/sh
# Arranque del contenedor: aplica las migraciones pendientes y levanta Gunicorn.
# Los catálogos y las cuentas iniciales se cargan una sola vez, a mano (ver README, «Despliegue»),
# porque cargar_catalogos sobrescribiría lo que el administrador edite.
set -e
python manage.py migrate --noinput
exec gunicorn -c gunicorn.conf.py config.wsgi
