"""
Datos iniciales de los catálogos. Los carga el comando `cargar_catalogos`.

Son los valores de referencia del motor de análisis (estándares EARS,
ISO/IEC 25010 e ISO/IEC/IEEE 29148). Después de cargarlos, el Administrador
puede modificarlos desde la pantalla Catálogos o desde /admin/.
"""

TIPOS_FUENTE = [
    'Minuta de reunión',
    'Transcripción de entrevista',
    'Notas del analista',
    'Correo / mensaje',
]

# (nombre, proveedor, identificador_api, activo)
# Claude necesita su clave (Catálogos → Modelos o ANTHROPIC_API_KEY en .env); el simulado funciona sin conexión.
MODELOS_LENGUAJE = [
    ('Simulado (reglas)', 'Local', 'simulado', True),
    ('Claude (Anthropic)', 'Anthropic', 'claude-opus-5-5', True),
    ('GPT (OpenAI)', 'OpenAI', 'gpt', False),
]

# (número, nombre, descripción, icono Bootstrap)
FASES_PIPELINE = [
    (1, 'Extracción de entidades',
     'Segmentación del texto y extracción de actor, acción, objeto y condición.', 'bi-diagram-3'),
    (2, 'Clasificación ISO/IEC 25010',
     'Separación en funcionales y no funcionales con su subcaracterística de calidad.', 'bi-tags'),
    (3, 'Análisis de ambigüedad',
     'Detección de defectos léxicos según ISO/IEC/IEEE 29148 (reglas + modelo de lenguaje).', 'bi-search'),
    (4, 'Normalización EARS',
     'Reescritura en sintaxis EARS; el analista acepta o corrige cada propuesta.', 'bi-magic'),
    (5, 'Organización modular',
     'Identificadores únicos, agrupación en módulos, prioridad MoSCoW y criterios de aceptación.', 'bi-grid-1x2'),
    (6, 'Compilación documental',
     'Generación del SRS con glosario y matriz de trazabilidad (DOCX / PDF).', 'bi-file-earmark-text'),
]

# (nombre, plantilla, ejemplo)
PATRONES_EARS = [
    ('Ubicuo', 'El <sistema> deberá <respuesta>.',
     'El sistema deberá registrar la fecha de cada cita.'),
    ('Dirigido por evento', 'Cuando <disparador>, el <sistema> deberá <respuesta>.',
     'Cuando el paciente agende, el sistema deberá enviar un correo.'),
    ('Dirigido por estado', 'Mientras <estado>, el <sistema> deberá <respuesta>.',
     'Mientras la cita esté pendiente, el sistema deberá permitir cancelarla.'),
    ('No deseado', 'Si <condición no deseada>, entonces el <sistema> deberá <respuesta>.',
     'Si el pago falla, entonces el sistema deberá liberar el horario.'),
    ('Opcional', 'Donde <característica incluida>, el <sistema> deberá <respuesta>.',
     'Donde exista módulo de reportes, el sistema deberá exportar a PDF.'),
    ('Complejo', 'Mientras <estado>, cuando <disparador>, el <sistema> deberá <respuesta>.',
     'Mientras haya conexión, cuando se confirme la cita, el sistema deberá sincronizar la agenda.'),
]

# Característica de calidad -> subcaracterísticas (ISO/IEC 25010)
TAXONOMIA_ISO25010 = {
    'Adecuación funcional': ['Completitud funcional', 'Corrección funcional', 'Pertinencia funcional'],
    'Eficiencia de desempeño': ['Comportamiento temporal', 'Utilización de recursos', 'Capacidad'],
    'Compatibilidad': ['Coexistencia', 'Interoperabilidad'],
    'Usabilidad': ['Reconocibilidad', 'Aprendizaje', 'Operabilidad', 'Protección ante errores',
                   'Estética', 'Accesibilidad'],
    'Fiabilidad': ['Madurez', 'Disponibilidad', 'Tolerancia a fallos', 'Recuperabilidad'],
    'Seguridad': ['Confidencialidad', 'Integridad', 'No repudio', 'Responsabilidad', 'Autenticidad'],
    'Mantenibilidad': ['Modularidad', 'Reusabilidad', 'Analizabilidad', 'Modificabilidad',
                       'Capacidad de prueba'],
    'Portabilidad': ['Adaptabilidad', 'Instalabilidad', 'Reemplazabilidad'],
}

# (nombre, descripción) según ISO/IEC/IEEE 29148
TIPOS_DEFECTO = [
    ('Ambigüedad', 'El enunciado admite más de una interpretación.'),
    ('No verificable', 'No existe una forma objetiva de comprobar que se cumple.'),
    ('Incompletitud', 'Falta información o la enumeración queda abierta.'),
    ('Multiplicidad', 'Un mismo enunciado expresa más de un requisito.'),
]

# (código, tipo de defecto, patrón, acción sugerida, activa)
# El patrón es una lista de términos separados por coma. La fase 3 del
# pipeline los buscará en cada enunciado.
REGLAS_LEXICAS = [
    ('RL-01', 'Ambigüedad', 'rápido, fácil, amigable, adecuado, adecuadamente, eficiente',
     'Solicitar métrica cuantificable', True),
    ('RL-02', 'No verificable', 'mucho, poco, suficiente, bastante',
     'Solicitar umbral numérico', True),
    ('RL-03', 'Incompletitud', 'etc., entre otros, y/o, TBD',
     'Solicitar enumeración cerrada', True),
    ('RL-04', 'Multiplicidad', 'Más de un verbo principal coordinado con "y"',
     'Sugerir división del requisito', True),
    ('RL-05', 'Ambigüedad', 'debería, podría, sería bueno',
     'Reemplazar por "deberá"', True),
    ('RL-06', 'Ambigüedad', 'normalmente, generalmente, a veces',
     'Solicitar condición explícita', False),
]

# (nombre, descripción)
PLANTILLAS_SRS = [
    ('ISO/IEC/IEEE 29148 – Completa', 'Incluye todas las secciones del estándar.'),
    ('ISO/IEC/IEEE 29148 – Resumida', 'Solo introducción y requisitos.'),
]

# (número, título)
SECCIONES_SRS = [
    (1, 'Introducción'),
    (2, 'Descripción general'),
    (3, 'Requisitos funcionales'),
    (4, 'Requisitos no funcionales'),
    (5, 'Matriz de trazabilidad'),
    (6, 'Glosario'),
]
