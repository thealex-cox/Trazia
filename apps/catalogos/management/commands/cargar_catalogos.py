from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalogos import datos_iniciales as datos
from apps.catalogos.models import (
    CaracteristicaCalidad, FasePipeline, FuncionRevision, ModeloLenguaje, PatronEars, PlantillaSrs,
    ReglaLexica, SeccionSrs, SubcaracteristicaCalidad, TipoDefecto, TipoFuente,
)


class Command(BaseCommand):
    help = 'Carga (o actualiza) los catálogos base: fases, EARS, ISO/IEC 25010, reglas léxicas, etc.'

    @transaction.atomic
    def handle(self, *args, **options):
        # update_or_create busca por la clave natural (nombre, número o código):
        # si existe, lo actualiza; si no, lo crea. Así el comando se puede repetir.

        for nombre in datos.TIPOS_FUENTE:
            TipoFuente.objects.get_or_create(nombre=nombre)

        for nombre, proveedor, identificador, activo in datos.MODELOS_LENGUAJE:
            ModeloLenguaje.objects.update_or_create(nombre=nombre, defaults={
                'proveedor': proveedor, 'identificador_api': identificador, 'activo': activo})

        for numero, nombre, descripcion, icono in datos.FASES_PIPELINE:
            FasePipeline.objects.update_or_create(numero=numero, defaults={
                'nombre': nombre, 'descripcion': descripcion, 'icono': icono})

        for nombre, plantilla, ejemplo in datos.PATRONES_EARS:
            PatronEars.objects.update_or_create(nombre=nombre, defaults={
                'plantilla': plantilla, 'ejemplo': ejemplo})

        for caracteristica, subcaracteristicas in datos.TAXONOMIA_ISO25010.items():
            padre, _ = CaracteristicaCalidad.objects.get_or_create(nombre=caracteristica)
            for sub in subcaracteristicas:
                SubcaracteristicaCalidad.objects.get_or_create(caracteristica_calidad=padre, nombre=sub)

        for nombre, descripcion in datos.TIPOS_DEFECTO:
            TipoDefecto.objects.update_or_create(nombre=nombre, defaults={'descripcion': descripcion})

        for codigo, tipo, patron, accion, activa in datos.REGLAS_LEXICAS:
            ReglaLexica.objects.update_or_create(codigo=codigo, defaults={
                'tipo_defecto': TipoDefecto.objects.get(nombre=tipo),
                'patron': patron, 'accion_sugerida': accion, 'activa': activa})

        for nombre, descripcion in datos.PLANTILLAS_SRS:
            PlantillaSrs.objects.update_or_create(nombre=nombre, defaults={'descripcion': descripcion})

        for numero, titulo in datos.SECCIONES_SRS:
            SeccionSrs.objects.update_or_create(numero=numero, defaults={'titulo': titulo})
        # Secciones de la estructura anterior (6 secciones) que ya no existen en la de ISO 29148 (5)
        SeccionSrs.objects.filter(numero__gt=len(datos.SECCIONES_SRS), versiones__isnull=True).delete()

        for orden, nombre, icono, alcance, caracteristicas, descripcion, lista in datos.FUNCIONES_REVISION:
            # get_or_create: si el administrador ya ajustó una función, no se pisan sus cambios
            funcion, creada = FuncionRevision.objects.get_or_create(nombre=nombre, defaults={
                'orden': orden, 'icono': icono, 'alcance': alcance, 'descripcion': descripcion,
                'lista_verificacion': '\n'.join(lista),
                'aprueba_srs': nombre == datos.FUNCION_APRUEBA_SRS
                and not FuncionRevision.objects.filter(aprueba_srs=True).exists()})
            if creada:
                funcion.caracteristicas.set(CaracteristicaCalidad.objects.filter(nombre__in=caracteristicas))

        resumen = {
            'Tipos de fuente': TipoFuente.objects.count(),
            'Modelos de lenguaje': ModeloLenguaje.objects.count(),
            'Fases del pipeline': FasePipeline.objects.count(),
            'Patrones EARS': PatronEars.objects.count(),
            'Características ISO 25010': CaracteristicaCalidad.objects.count(),
            'Subcaracterísticas ISO 25010': SubcaracteristicaCalidad.objects.count(),
            'Tipos de defecto': TipoDefecto.objects.count(),
            'Reglas léxicas': ReglaLexica.objects.count(),
            'Plantillas SRS': PlantillaSrs.objects.count(),
            'Secciones SRS': SeccionSrs.objects.count(),
            'Funciones de revisión': FuncionRevision.objects.count(),
        }
        for tabla, total in resumen.items():
            self.stdout.write(f'  {tabla}: {total}')
        self.stdout.write(self.style.SUCCESS('Catálogos cargados.'))
