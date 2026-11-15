"""
Respuestas predefinidas (preguntas frecuentes) por palabras clave.

Es el respaldo del asistente: se usa cuando no hay clave de la API, el modelo elegido es el simulado o la API
falla. Así el chat nunca queda sin responder. Mismo formato que las respuestas de Claude (ver formato.py).
"""

RESPUESTAS = [
    (['ears'],
     'EARS (Easy Approach to Requirements Syntax) es una sintaxis para redactar requisitos sin ambigüedad. '
     'Tiene 5 patrones:\n- **Ubicuo:** El sistema deberá…\n- **Por evento:** Cuando…, el sistema deberá…\n'
     '- **Por estado:** Mientras…, el sistema deberá…\n- **No deseado:** Si…, entonces el sistema deberá…\n'
     '- **Opcional:** Donde…, el sistema deberá…'),
    (['defecto', 'ambig', 'calidad', '29148'],
     'Según ISO/IEC/IEEE 29148 detecto 4 tipos de defectos:\n'
     '- **Ambigüedad:** términos vagos como «rápido» o «adecuado».\n'
     '- **No verificable:** sin umbral medible («mucho», «poco»).\n'
     '- **Incompletitud:** enumeraciones abiertas («etc.», «entre otros»).\n'
     '- **Multiplicidad:** varios requisitos en un solo enunciado.'),
    (['moscow', 'prioridad', 'priorizar'],
     'MoSCoW es una técnica de priorización:\n- **Must:** imprescindible.\n- **Should:** importante, no crítico.\n'
     '- **Could:** deseable si hay tiempo.\n- **Won\'t:** fuera de esta versión.\n'
     'Puedes cambiarla en el detalle de cada requisito.'),
    (['export', 'srs', 'pdf', 'docx', 'word', 'documento'],
     'Abre el proyecto y entra a **Documento SRS**. Elige la plantilla y las secciones, revisa la vista previa y pulsa '
     '**Generar DOCX y PDF**: se crea una versión (1.0, 1.1…) con ambos archivos. Si hay requisitos sin aprobar, sale '
     'como borrador; si todos están aprobados, el revisor puede aprobar el SRS.'),
    (['25010', 'iso', 'clasific', 'no funcional', 'categor'],
     'ISO/IEC 25010 define 8 características de calidad: Adecuación funcional, Eficiencia de desempeño, '
     'Compatibilidad, Usabilidad, Fiabilidad, Seguridad, Mantenibilidad y Portabilidad. Las uso para clasificar los '
     'requisitos no funcionales.'),
    (['given', 'gherkin', 'criterio', 'aceptaci'],
     'Los criterios Given-When-Then describen cómo verificar un requisito:\n**Dado** el paciente ha iniciado sesión,\n'
     '**Cuando** confirma una cita,\n**Entonces** recibe un correo de confirmación.'),
    (['pipeline', 'fase', 'proces'],
     'El pipeline tiene 6 fases: (1) extracción de entidades, (2) clasificación ISO/IEC 25010, (3) análisis de '
     'ambigüedad, (4) normalización EARS, (5) organización modular y (6) compilación documental. Las fases 1–4 se '
     'ejecutan con **Procesar textos**; la 4 espera tu validación, la 5 se lanza con **Organizar requisitos** y la 6 '
     'al generar el SRS.'),
    (['cargar', 'subir', 'texto', 'archivo', 'ingesta'],
     'Abre el proyecto y entra a **Cargar texto**: pega el texto o sube archivos .txt/.md (máx. 5 MB, en '
     'español). Luego ve a **Procesamiento**, elige los textos y pulsa **Procesar textos**.'),
    (['revis', 'aprob', 'observ'],
     'Para enviar un requisito a revisión debe tener el enunciado EARS sin [marcadores], al menos un criterio '
     'Given-When-Then, módulo y prioridad. El revisor puede **aprobarlo** u **observarlo**; si lo observa, corriges, '
     'marcas la observación como resuelta y lo reenvías. Estados: Borrador → En revisión → Observado / Aprobado.'),
    (['rol', 'admin', 'analista', 'revisor', 'permiso', 'quién', 'quien'],
     'Hay 3 roles:\n- **Administrador:** gestiona cuentas, catálogos y equipos; ve todos los proyectos '
     'en solo lectura (no edita ni aprueba requisitos).\n'
     '- **Analista:** crea proyectos, sube textos, ejecuta el pipeline, valida los requisitos y genera el SRS.\n'
     '- **Revisor:** aprueba u observa los requisitos y aprueba el SRS final.\n'
     'Más detalle en [Ayuda: roles](/ayuda/).'),
    (['hola', 'buenas', 'buenos'],
     '¡Hola! ¿Sobre qué tema necesitas ayuda? Puedes usar las sugerencias de abajo.'),
    (['gracias'],
     '¡Con gusto! Si tienes otra duda, aquí estaré.'),
]

POR_DEFECTO = ('Sin conexión con Claude solo puedo responder preguntas frecuentes. Prueba preguntarme por EARS, '
               'defectos de calidad, MoSCoW, ISO/IEC 25010, el pipeline o cómo exportar el SRS.')


def responder(pregunta):
    p = pregunta.lower()
    for claves, texto in RESPUESTAS:
        if any(c in p for c in claves):
            return texto
    return POR_DEFECTO
