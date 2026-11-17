from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from apps.cuentas.roles import ADMINISTRADOR, ANALISTA, REVISOR, ROLES
from apps.cuentas.views import CUENTAS_DEMO

DATOS = {
    'admin': {'first_name': 'Roberto', 'last_name': 'Salazar', 'email': 'rsalazar@trazia.ec', 'rol': ADMINISTRADOR, 'is_staff': True, 'is_superuser': True},
    'analista': {'first_name': 'Daniela', 'last_name': 'Torres', 'email': 'dtorres@trazia.ec', 'rol': ANALISTA},
    'revisor': {'first_name': 'María Fernanda', 'last_name': 'León', 'email': 'mleon@trazia.ec', 'rol': REVISOR},
}

# Revisores adicionales para mostrar la revisión por funciones (no aparecen en la pantalla de inicio de sesión)
REVISORES_EXTRA = [
    {'usuario': 'revisor_tecnico', 'clave': 'Revisor2026!', 'first_name': 'Jorge', 'last_name': 'Paredes',
     'email': 'jparedes@trazia.ec'},
    {'usuario': 'revisor_qa', 'clave': 'Revisor2026!', 'first_name': 'Lucía', 'last_name': 'Mora',
     'email': 'lmora@trazia.ec'},
]


class Command(BaseCommand):
    help = 'Crea los grupos de roles y una cuenta de demostración por cada rol.'

    def handle(self, *args, **options):
        for rol in ROLES:
            Group.objects.get_or_create(name=rol)

        User = get_user_model()
        for cuenta in CUENTAS_DEMO:
            datos = dict(DATOS[cuenta['usuario']])
            rol = datos.pop('rol')
            usuario, creado = User.objects.update_or_create(username=cuenta['usuario'], defaults=datos)
            usuario.set_password(cuenta['clave'])
            usuario.save()
            usuario.groups.set([Group.objects.get(name=rol)])
            accion = 'Creado' if creado else 'Actualizado'
            self.stdout.write(self.style.SUCCESS(f'{accion}: {usuario.username} ({rol})'))

        for cuenta in REVISORES_EXTRA:
            datos = {k: v for k, v in cuenta.items() if k not in ('usuario', 'clave')}
            usuario, creado = User.objects.update_or_create(username=cuenta['usuario'], defaults=datos)
            usuario.set_password(cuenta['clave'])
            usuario.save()
            usuario.groups.set([Group.objects.get(name=REVISOR)])
            accion = 'Creado' if creado else 'Actualizado'
            self.stdout.write(self.style.SUCCESS(f'{accion}: {usuario.username} ({REVISOR})'))
