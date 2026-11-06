from django.db import migrations

# Descripciones de las fases 4 y 5 en palabras simples (sin «human-in-the-loop» ni «Given-When-Then»).
CAMBIOS = {
    4: ('Reescritura en sintaxis EARS con validación del analista (human-in-the-loop).',
        'Reescritura en sintaxis EARS; el analista acepta o corrige cada propuesta.'),
    5: ('Identificadores únicos, agrupación en módulos, MoSCoW y criterios Given-When-Then.',
        'Identificadores únicos, agrupación en módulos, prioridad MoSCoW y criterios de aceptación.'),
}


def aplicar(apps, schema_editor, sentido):
    Fase = apps.get_model('catalogos', 'FasePipeline')
    for numero, textos in CAMBIOS.items():
        antes, despues = textos if sentido == 1 else textos[::-1]
        # Solo si el administrador no la cambió a mano
        Fase.objects.filter(numero=numero, descripcion=antes).update(descripcion=despues)


class Migration(migrations.Migration):
    dependencies = [('catalogos', '0001_initial')]
    operations = [migrations.RunPython(lambda a, s: aplicar(a, s, 1), lambda a, s: aplicar(a, s, -1))]
