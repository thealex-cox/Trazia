# Número de cada texto dentro de su proyecto ("Texto directo #1") en lugar del id global de la tabla

from django.conf import settings
from django.db import migrations, models


def numerar_textos_existentes(apps, schema_editor):
    """1, 2, 3... por proyecto, en el orden en que se cargaron; el contador del proyecto queda en el último."""
    FuenteTexto = apps.get_model('proyectos', 'FuenteTexto')
    Proyecto = apps.get_model('proyectos', 'Proyecto')
    contadores = {}
    for fuente in FuenteTexto.objects.order_by('proyecto_id', 'creado_en', 'pk').only('pk', 'proyecto_id'):
        contadores[fuente.proyecto_id] = contadores.get(fuente.proyecto_id, 0) + 1
        FuenteTexto.objects.filter(pk=fuente.pk).update(numero=contadores[fuente.proyecto_id])
    for proyecto_id, ultimo in contadores.items():
        Proyecto.objects.filter(pk=proyecto_id).update(ultimo_numero_fuente=ultimo)


class Migration(migrations.Migration):

    dependencies = [
        ('catalogos', '0005_funcion_aprueba_srs'),
        ('proyectos', '0004_lider_y_modulos_del_analista'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='proyecto',
            name='ultimo_numero_fuente',
            field=models.PositiveIntegerField(default=0, editable=False),
        ),
        migrations.AddField(
            model_name='fuentetexto',
            name='numero',
            field=models.PositiveIntegerField(default=0, editable=False),
        ),
        migrations.RunPython(numerar_textos_existentes, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='fuentetexto',
            constraint=models.UniqueConstraint(fields=('proyecto', 'numero'), name='proyectos_fuente_texto_numero_uk'),
        ),
    ]
