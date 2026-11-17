"""
Carga usuarios de prueba: analistas y revisores con nombres realistas.

    python manage.py crear_usuarios_prueba                 # 20 analistas y 20 revisores
    python manage.py crear_usuarios_prueba --cantidad 30   # 30 de cada rol
    python manage.py crear_usuarios_prueba --borrar        # elimina los usuarios de prueba

Usuarios: analista01…analista20 y revisor01…revisor20. Todos con la clave Trazia2026!
Se puede repetir sin duplicar: si el usuario ya existe, se actualiza.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models.deletion import ProtectedError

from apps.cuentas.roles import ANALISTA, REVISOR, ROLES

CLAVE = 'Trazia2026!'

NOMBRES = [
    'Andrea', 'Bryan', 'Camila', 'Diego', 'Elena', 'Fernando', 'Gabriela', 'Héctor', 'Isabel', 'Javier',
    'Karla', 'Luis', 'Mariana', 'Nicolás', 'Paola', 'Ricardo', 'Sofía', 'Tomás', 'Valeria', 'Xavier',
    'Adriana', 'Bernardo', 'Carolina', 'Daniel', 'Estefanía', 'Francisco', 'Gloria', 'Iván', 'Jimena', 'Kevin',
]
APELLIDOS = [
    'Alvarado', 'Benítez', 'Cedeño', 'Delgado', 'Espinoza', 'Fajardo', 'Guerrero', 'Herrera', 'Intriago', 'Jaramillo',
    'Loor', 'Macías', 'Navarrete', 'Ortiz', 'Pazmiño', 'Quiñónez', 'Rivera', 'Salazar', 'Tapia', 'Vera',
    'Zambrano', 'Andrade', 'Bravo', 'Castro', 'Duarte', 'Encalada', 'Franco', 'García', 'Moreira', 'Villacís',
]


def _sin_tildes(texto):
    return texto.lower().translate(str.maketrans('áéíóúñü', 'aeiounu'))


def _persona(indice, desplazamiento):
    """Nombre y apellido distintos para cada usuario (los revisores usan otra combinación que los analistas)."""
    nombre = NOMBRES[(indice + desplazamiento) % len(NOMBRES)]
    apellido = APELLIDOS[(indice * 7 + desplazamiento) % len(APELLIDOS)]
    return nombre, apellido


class Command(BaseCommand):
    help = 'Crea analistas y revisores de prueba (analista01…, revisor01…; clave Trazia2026!).'

    def add_arguments(self, parser):
        parser.add_argument('--cantidad', type=int, default=20, help='Usuarios por rol (por defecto 20).')
        parser.add_argument('--borrar', action='store_true', help='Elimina los usuarios de prueba.')

    def handle(self, *args, **opciones):
        cantidad = max(1, min(opciones['cantidad'], 99))
        if opciones['borrar']:
            return self._borrar()
        for rol in ROLES:
            Group.objects.get_or_create(name=rol)
        # Una sola vez: calcular el hash es lento a propósito y todos comparten la clave de prueba
        clave = make_password(CLAVE)
        creados = actualizados = 0
        with transaction.atomic():
            for prefijo, rol, desplazamiento in (('analista', ANALISTA, 0), ('revisor', REVISOR, 13)):
                grupo = Group.objects.get(name=rol)
                for i in range(1, cantidad + 1):
                    nombre, apellido = _persona(i, desplazamiento)
                    usuario, creado = get_user_model().objects.update_or_create(
                        username=f'{prefijo}{i:02d}',
                        defaults={'first_name': nombre, 'last_name': apellido, 'is_active': True,
                                  'email': f'{_sin_tildes(nombre)}.{_sin_tildes(apellido)}{i:02d}@trazia.ec',
                                  'password': clave})
                    usuario.groups.set([grupo])
                    creados += creado
                    actualizados += not creado
        self.stdout.write(self.style.SUCCESS(
            f'{cantidad} analistas (analista01…analista{cantidad:02d}) y {cantidad} revisores '
            f'(revisor01…revisor{cantidad:02d}): {creados} creados, {actualizados} actualizados.'))
        self.stdout.write(f'  Clave de todos: {CLAVE}')

    def _borrar(self):
        usuarios = get_user_model().objects.filter(username__regex=r'^(analista|revisor)\d{2}$')
        borrados = protegidos = 0
        for usuario in usuarios:
            try:
                usuario.delete()
                borrados += 1
            except ProtectedError:  # ya participa en proyectos: se desactiva en lugar de borrarse
                usuario.is_active = False
                usuario.save(update_fields=['is_active'])
                protegidos += 1
        self.stdout.write(self.style.SUCCESS(
            f'{borrados} usuarios de prueba eliminados'
            + (f'; {protegidos} desactivados porque ya tienen actividad en proyectos.' if protegidos else '.')))
