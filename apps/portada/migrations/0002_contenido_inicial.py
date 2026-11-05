"""Contenido inicial de la página de inicio (el administrador lo cambia desde Catálogos)."""

from django.db import migrations

DIAPOSITIVAS = [
    ('Del lenguaje natural a requisitos verificables',
     'Pega una minuta o una entrevista y Trazia propone requisitos en sintaxis EARS, clasificados según ISO/IEC 25010.',
     'bi-magic', 'Solicitar acceso', '/cuentas/registro/'),
    ('Detecta ambigüedades antes de que cuesten caro',
     'Reglas basadas en ISO/IEC/IEEE 29148 señalan términos vagos, enunciados incompletos y requisitos no verificables.',
     'bi-search', 'Cómo funciona', '#como-funciona'),
    ('Revisión con trazabilidad completa',
     'Analistas y revisores trabajan sobre el mismo requisito; cada cambio queda registrado y enlazado a su texto de origen.',
     'bi-diagram-3', 'Ver funciones', '#funciones'),
    ('Tu SRS listo en DOCX y PDF',
     'Genera versiones 1.0, 1.1… del documento de especificación conforme a ISO/IEC/IEEE 29148:2018.',
     'bi-file-earmark-text', 'Iniciar sesión', '/cuentas/login/'),
]

PREGUNTAS = [
    ('¿Qué es Trazia?',
     'Una plataforma web que transforma textos en lenguaje natural (minutas, entrevistas, notas) en una especificación '
     'de requisitos de software, con validación humana en cada paso.'),
    ('¿Necesito saber EARS o las normas ISO?',
     'No. Trazia propone el enunciado con el patrón EARS adecuado y la clasificación ISO/IEC 25010; tú decides si la '
     'aceptas, la editas o la rechazas. El asistente virtual te explica cada concepto.'),
    ('¿La inteligencia artificial decide por mí?',
     'No. La IA (Claude) solo sugiere: cada requisito lo valida un analista y lo aprueba un revisor. Sin conexión, '
     'Trazia usa un modelo por reglas.'),
    ('¿Cómo obtengo una cuenta?',
     'Pulsa «Solicitar acceso» y completa tus datos. Un administrador revisa la solicitud y te asigna el rol de '
     'analista o de revisor. Puedes consultar el estado de tu solicitud en cualquier momento.'),
    ('¿Qué textos puedo cargar?',
     'Texto pegado o archivos .txt y .md en español, de hasta 5 MB.'),
    ('¿Quién ve mis proyectos?',
     'Solo las personas asignadas al proyecto y el administrador. El asistente virtual también respeta esos permisos.'),
]


def cargar(apps, schema_editor):
    Diapositiva = apps.get_model('portada', 'Diapositiva')
    PreguntaFrecuente = apps.get_model('portada', 'PreguntaFrecuente')
    if not Diapositiva.objects.exists():
        Diapositiva.objects.bulk_create([
            Diapositiva(titulo=t, texto=x, icono=i, boton_texto=b, boton_enlace=e, orden=n)
            for n, (t, x, i, b, e) in enumerate(DIAPOSITIVAS, 1)])
    if not PreguntaFrecuente.objects.exists():
        PreguntaFrecuente.objects.bulk_create([
            PreguntaFrecuente(pregunta=p, respuesta=r, orden=n) for n, (p, r) in enumerate(PREGUNTAS, 1)])


class Migration(migrations.Migration):

    dependencies = [('portada', '0001_initial')]

    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
