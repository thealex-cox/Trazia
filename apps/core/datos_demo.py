"""
Datos de demostración (quemados) para el prototipo de diseño.

Se reemplazarán por consultas a PostgreSQL y por el pipeline NLP en los
siguientes avances. Caso de estudio: sistema de citas de una clínica.
"""

ROLES = ['Administrador', 'Analista de requisitos', 'Revisor / Interesado']

USUARIOS = [
    {'id': 1, 'nombre': 'Alex Chica', 'iniciales': 'AC', 'correo': 'achicac2@unemi.edu.ec', 'rol': 'Administrador', 'proyectos': 4, 'activo': True, 'ultimo_acceso': 'Hoy, 09:12'},
    {'id': 2, 'nombre': 'Daniela Torres', 'iniciales': 'DT', 'correo': 'dtorres@trazia.ec', 'rol': 'Analista de requisitos', 'proyectos': 3, 'activo': True, 'ultimo_acceso': 'Hoy, 10:40'},
    {'id': 3, 'nombre': 'María Fernanda León', 'iniciales': 'ML', 'correo': 'mleon@clinicasanrafael.ec', 'rol': 'Revisor / Interesado', 'proyectos': 1, 'activo': True, 'ultimo_acceso': 'Ayer, 17:05'},
    {'id': 4, 'nombre': 'Carlos Mendoza', 'iniciales': 'CM', 'correo': 'cmendoza@unemi.edu.ec', 'rol': 'Analista de requisitos', 'proyectos': 2, 'activo': True, 'ultimo_acceso': '02/10/2026'},
    {'id': 5, 'nombre': 'Jorge Villacís', 'iniciales': 'JV', 'correo': 'jvillacis@farmaplus.ec', 'rol': 'Revisor / Interesado', 'proyectos': 1, 'activo': False, 'ultimo_acceso': '15/09/2026'},
]

PROYECTOS = [
    {
        'id': 1, 'codigo': 'PRY-001', 'nombre': 'Sistema de citas médicas',
        'cliente': 'Clínica San Rafael', 'descripcion': 'Agendamiento de citas, historial de pacientes y notificaciones.',
        'analista': 'Daniela Torres', 'revisor': 'María Fernanda León',
        'requisitos': 24, 'aprobados': 14, 'estado': 'En revisión', 'fase': 5, 'actualizado': 'Hoy, 10:40',
    },
    {
        'id': 2, 'codigo': 'PRY-002', 'nombre': 'Inventario de farmacia',
        'cliente': 'FarmaPlus S.A.', 'descripcion': 'Control de stock, lotes, caducidad y proveedores.',
        'analista': 'Carlos Mendoza', 'revisor': 'Jorge Villacís',
        'requisitos': 18, 'aprobados': 18, 'estado': 'Aprobado', 'fase': 6, 'actualizado': '03/10/2026',
    },
    {
        'id': 3, 'codigo': 'PRY-003', 'nombre': 'Portal de matrícula estudiantil',
        'cliente': 'UNEMI – Secretaría', 'descripcion': 'Matrícula en línea, cupos por paralelo y pagos.',
        'analista': 'Daniela Torres', 'revisor': 'Sin asignar',
        'requisitos': 9, 'aprobados': 0, 'estado': 'Borrador', 'fase': 3, 'actualizado': 'Ayer, 16:22',
    },
    {
        'id': 4, 'codigo': 'PRY-004', 'nombre': 'App de reparto a domicilio',
        'cliente': 'RapiEntrega', 'descripcion': 'Pedidos, seguimiento de repartidores y pagos móviles.',
        'analista': 'Carlos Mendoza', 'revisor': 'María Fernanda León',
        'requisitos': 31, 'aprobados': 11, 'estado': 'Observado', 'fase': 5, 'actualizado': '01/10/2026',
    },
]

FASES_PIPELINE = [
    {'n': 1, 'nombre': 'Extracción de entidades', 'icono': 'bi-diagram-3', 'detalle': 'Segmentación del texto y extracción de actor, acción, objeto y condición (spaCy).', 'estado': 'completada', 'duracion': '1.2 s', 'resultado': '27 enunciados candidatos · 3 descartados como ruido'},
    {'n': 2, 'nombre': 'Clasificación ISO/IEC 25010', 'icono': 'bi-tags', 'detalle': 'Separación en funcionales y no funcionales con su subcaracterística de calidad (LLM).', 'estado': 'completada', 'duracion': '4.8 s', 'resultado': '17 funcionales · 7 no funcionales'},
    {'n': 3, 'nombre': 'Análisis de ambigüedad', 'icono': 'bi-search', 'detalle': 'Detección de defectos léxicos según ISO/IEC/IEEE 29148 (reglas + LLM).', 'estado': 'completada', 'duracion': '2.1 s', 'resultado': '11 defectos en 8 requisitos'},
    {'n': 4, 'nombre': 'Normalización EARS', 'icono': 'bi-magic', 'detalle': 'Reescritura en sintaxis EARS con validación del analista (human-in-the-loop).', 'estado': 'en_curso', 'duracion': '—', 'resultado': '16 de 24 validados por el analista'},
    {'n': 5, 'nombre': 'Organización modular', 'icono': 'bi-grid-1x2', 'detalle': 'Identificadores únicos, agrupación en módulos, MoSCoW y criterios Given-When-Then.', 'estado': 'pendiente', 'duracion': '—', 'resultado': ''},
    {'n': 6, 'nombre': 'Compilación documental', 'icono': 'bi-file-earmark-text', 'detalle': 'Generación del SRS con glosario y matriz de trazabilidad (DOCX / PDF).', 'estado': 'pendiente', 'duracion': '—', 'resultado': ''},
]

TEXTO_ORIGEN = (
    "Reunión con la Dra. León – 28/09/2026.\n"
    "Bueno, la idea es que los pacientes puedan sacar su cita desde el celular sin tener que llamar. "
    "Que el sistema sea rápido, que no se demore mucho al cargar los horarios. "
    "Cuando el paciente agende, le debería llegar un correo con la confirmación. "
    "El médico tiene que poder ver su agenda del día y las citas de la semana. "
    "Si un paciente no llega a la cita, la recepcionista la marca como inasistencia. "
    "(Interrupción: café, se retoma a los 5 minutos.) "
    "Los datos de los pacientes son delicados, tienen que estar protegidos adecuadamente. "
    "También sería bueno que se puedan ver reportes de citas por especialidad, etc."
)

FUENTE_MINUTA = 'minuta_reunion_28-09.txt'
FUENTE_ENTREVISTA = 'entrevista_recepcion.txt'
FUENTE_NOTAS = 'Notas del analista'

ESTADOS = {
    'Borrador': 'secondary',
    'En revisión': 'info',
    'Observado': 'warning',
    'Aprobado': 'success',
}

REQUISITOS = [
    {
        'id': 'RF-001', 'modulo': 'Agendamiento', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'origen': 'los pacientes puedan sacar su cita desde el celular sin tener que llamar',
        'ears': 'El sistema deberá permitir al paciente registrar una cita médica seleccionando especialidad, médico, fecha y horario disponible.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Paciente', 'accion': 'registrar', 'objeto': 'cita médica', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'el paciente ha iniciado sesión', 'when': 'selecciona especialidad, médico y un horario libre y confirma', 'then': 'la cita queda registrada con estado "Agendada"'},
        ],
    },
    {
        'id': 'RNF-001', 'modulo': 'Agendamiento', 'tipo': 'No funcional', 'categoria': 'Eficiencia de desempeño',
        'origen': 'que el sistema sea rápido, que no se demore mucho al cargar los horarios',
        'ears': 'Cuando el paciente solicite los horarios de un médico, el sistema deberá mostrarlos en un tiempo máximo de 2 segundos para el 95 % de las solicitudes.',
        'patron': 'Dirigido por evento', 'prioridad': 'Should', 'estado': 'Observado',
        'actor': 'Sistema', 'accion': 'mostrar', 'objeto': 'horarios disponibles', 'condicion': 'solicitud del paciente',
        'defectos': [
            {'tipo': 'Ambigüedad', 'termino': 'rápido', 'detalle': 'Término subjetivo sin métrica asociada.', 'severidad': 'Alta'},
            {'tipo': 'No verificable', 'termino': 'no se demore mucho', 'detalle': 'No define un umbral medible de tiempo.', 'severidad': 'Alta'},
        ],
        'criterios': [
            {'given': 'existen 50 usuarios concurrentes', 'when': 'un paciente consulta los horarios de un médico', 'then': 'la respuesta se muestra en ≤ 2 s'},
        ],
    },
    {
        'id': 'RF-002', 'modulo': 'Notificaciones', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'origen': 'Cuando el paciente agende, le debería llegar un correo con la confirmación',
        'ears': 'Cuando el paciente registre una cita, el sistema deberá enviar un correo electrónico de confirmación con fecha, hora, médico y consultorio.',
        'patron': 'Dirigido por evento', 'prioridad': 'Must', 'estado': 'En revisión',
        'actor': 'Sistema', 'accion': 'enviar', 'objeto': 'correo de confirmación', 'condicion': 'registro de cita',
        'defectos': [
            {'tipo': 'Incompletitud', 'termino': 'correo con la confirmación', 'detalle': 'No especifica el contenido mínimo del mensaje.', 'severidad': 'Media'},
        ],
        'criterios': [
            {'given': 'el paciente tiene un correo válido registrado', 'when': 'confirma una cita', 'then': 'recibe un correo con los datos de la cita en menos de 1 minuto'},
        ],
    },
    {
        'id': 'RF-003', 'modulo': 'Agenda médica', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'origen': 'El médico tiene que poder ver su agenda del día y las citas de la semana',
        'ears': 'El sistema deberá permitir al médico consultar su agenda diaria y semanal de citas.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Médico', 'accion': 'consultar', 'objeto': 'agenda de citas', 'condicion': '—',
        'defectos': [
            {'tipo': 'Multiplicidad', 'termino': 'agenda del día y las citas de la semana', 'detalle': 'Combina dos vistas en un solo enunciado (resuelto).', 'severidad': 'Baja'},
        ],
        'criterios': [
            {'given': 'el médico ha iniciado sesión', 'when': 'abre la opción "Mi agenda"', 'then': 'visualiza las citas del día y puede cambiar a la vista semanal'},
        ],
    },
    {
        'id': 'RF-004', 'modulo': 'Agenda médica', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'origen': 'Si un paciente no llega a la cita, la recepcionista la marca como inasistencia',
        'ears': 'Si el paciente no se presenta a la cita, entonces el sistema deberá permitir a la recepcionista registrar la inasistencia.',
        'patron': 'No deseado', 'prioridad': 'Should', 'estado': 'Borrador',
        'actor': 'Recepcionista', 'accion': 'registrar', 'objeto': 'inasistencia', 'condicion': 'paciente no se presenta',
        'defectos': [],
        'criterios': [
            {'given': 'la hora de la cita ha pasado', 'when': 'la recepcionista marca "No asistió"', 'then': 'la cita cambia a estado "Inasistencia"'},
        ],
    },
    {
        'id': 'RNF-002', 'modulo': 'Seguridad', 'tipo': 'No funcional', 'categoria': 'Seguridad',
        'origen': 'Los datos de los pacientes son delicados, tienen que estar protegidos adecuadamente',
        'ears': 'El sistema deberá cifrar los datos personales y clínicos de los pacientes en reposo con AES-256 y en tránsito con TLS 1.3.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'En revisión',
        'actor': 'Sistema', 'accion': 'cifrar', 'objeto': 'datos de pacientes', 'condicion': '—',
        'defectos': [
            {'tipo': 'Ambigüedad', 'termino': 'adecuadamente', 'detalle': 'Adverbio vago: no indica el mecanismo de protección.', 'severidad': 'Alta'},
            {'tipo': 'No verificable', 'termino': 'protegidos', 'detalle': 'No define un criterio de aceptación comprobable.', 'severidad': 'Media'},
        ],
        'criterios': [
            {'given': 'un registro de paciente almacenado', 'when': 'se inspecciona la base de datos', 'then': 'los campos sensibles están cifrados'},
        ],
    },
    {
        'id': 'RF-005', 'modulo': 'Reportes', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'origen': 'sería bueno que se puedan ver reportes de citas por especialidad, etc.',
        'ears': 'Donde el módulo de reportes esté habilitado, el sistema deberá generar reportes de citas agrupadas por especialidad y rango de fechas.',
        'patron': 'Opcional', 'prioridad': 'Could', 'estado': 'Borrador',
        'actor': 'Administrador', 'accion': 'generar', 'objeto': 'reporte de citas', 'condicion': 'módulo habilitado',
        'defectos': [
            {'tipo': 'Incompletitud', 'termino': 'etc.', 'detalle': 'Enumeración abierta: alcance indefinido.', 'severidad': 'Alta'},
            {'tipo': 'Ambigüedad', 'termino': 'sería bueno', 'detalle': 'Expresión de deseo, no de obligación.', 'severidad': 'Media'},
        ],
        'criterios': [],
    },
    {
        'id': 'RNF-003', 'modulo': 'Agendamiento', 'tipo': 'No funcional', 'categoria': 'Usabilidad',
        'origen': 'desde el celular',
        'ears': 'El sistema deberá adaptar su interfaz a pantallas de dispositivos móviles a partir de 360 px de ancho.',
        'patron': 'Ubicuo', 'prioridad': 'Should', 'estado': 'Aprobado',
        'actor': 'Sistema', 'accion': 'adaptar', 'objeto': 'interfaz', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'un dispositivo de 360 px de ancho', 'when': 'el paciente abre la página de citas', 'then': 'no existe desplazamiento horizontal'},
        ],
    },
    # --- Requisitos obtenidos de la entrevista con recepción y de las notas del analista ---
    {
        'id': 'RF-006', 'modulo': 'Agendamiento', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'el paciente tiene que poder cancelar la cita si ya no puede venir',
        'ears': 'Mientras la cita esté en estado Agendada, el sistema deberá permitir al paciente cancelarla hasta 2 horas antes de su inicio.',
        'patron': 'Dirigido por estado', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Paciente', 'accion': 'cancelar', 'objeto': 'cita médica', 'condicion': 'cita en estado Agendada',
        'defectos': [],
        'criterios': [
            {'given': 'una cita agendada para dentro de 5 horas', 'when': 'el paciente pulsa "Cancelar cita"', 'then': 'la cita cambia a "Cancelada" y el horario queda libre'},
        ],
    },
    {
        'id': 'RF-007', 'modulo': 'Agendamiento', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'muchos llaman para cambiar la hora de la cita',
        'ears': 'El sistema deberá permitir al paciente reprogramar una cita a otro horario disponible del mismo médico.',
        'patron': 'Ubicuo', 'prioridad': 'Should', 'estado': 'Aprobado',
        'actor': 'Paciente', 'accion': 'reprogramar', 'objeto': 'cita médica', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'una cita agendada', 'when': 'el paciente elige otro horario libre del mismo médico', 'then': 'la cita se actualiza y se libera el horario anterior'},
        ],
    },
    {
        'id': 'RF-008', 'modulo': 'Notificaciones', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'estaría bien que les llegue un recordatorio un día antes',
        'ears': 'Cuando falten 24 horas para una cita, el sistema deberá enviar un recordatorio al paciente por correo electrónico.',
        'patron': 'Dirigido por evento', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Sistema', 'accion': 'enviar', 'objeto': 'recordatorio', 'condicion': 'faltan 24 horas para la cita',
        'defectos': [],
        'criterios': [
            {'given': 'una cita agendada para mañana a las 10:00', 'when': 'son las 10:00 de hoy', 'then': 'el paciente recibe el recordatorio por correo'},
        ],
    },
    {
        'id': 'RF-009', 'modulo': 'Pacientes', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'que los pacientes se registren con su cédula',
        'ears': 'El sistema deberá permitir al paciente registrarse con número de cédula, nombres, correo electrónico y teléfono.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Paciente', 'accion': 'registrarse', 'objeto': 'cuenta de paciente', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'una cédula no registrada', 'when': 'el paciente completa el formulario de registro', 'then': 'se crea su cuenta y puede iniciar sesión'},
        ],
    },
    {
        'id': 'RF-010', 'modulo': 'Pacientes', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'el doctor quiere ver las citas anteriores del paciente',
        'ears': 'El sistema deberá permitir al médico consultar el historial de citas de un paciente.',
        'patron': 'Ubicuo', 'prioridad': 'Should', 'estado': 'Aprobado',
        'actor': 'Médico', 'accion': 'consultar', 'objeto': 'historial de citas', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'un paciente con 3 citas anteriores', 'when': 'el médico abre su ficha', 'then': 'visualiza las 3 citas ordenadas por fecha'},
        ],
    },
    {
        'id': 'RF-011', 'modulo': 'Agenda médica', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'cada doctor tiene sus propios horarios',
        'ears': 'El sistema deberá permitir al médico configurar sus horarios de atención por día de la semana.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Médico', 'accion': 'configurar', 'objeto': 'horarios de atención', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'el médico atiende lunes de 08:00 a 12:00', 'when': 'guarda ese horario', 'then': 'los pacientes solo ven turnos libres en ese rango'},
        ],
    },
    {
        'id': 'RF-012', 'modulo': 'Agenda médica', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'cuando el doctor se va de vacaciones no se deberían poder sacar citas',
        'ears': 'Cuando el médico registre un período de ausencia, el sistema deberá bloquear los horarios de ese período para nuevas citas.',
        'patron': 'Dirigido por evento', 'prioridad': 'Should', 'estado': 'Aprobado',
        'actor': 'Médico', 'accion': 'bloquear', 'objeto': 'horarios', 'condicion': 'registro de ausencia',
        'defectos': [],
        'criterios': [
            {'given': 'el médico registra vacaciones del 1 al 15', 'when': 'un paciente busca turnos en esas fechas', 'then': 'no aparecen horarios disponibles'},
        ],
    },
    {
        'id': 'RF-013', 'modulo': 'Recepción', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'nosotras también agendamos a los que llaman por teléfono',
        'ears': 'El sistema deberá permitir a la recepcionista registrar citas en nombre de un paciente.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Recepcionista', 'accion': 'registrar', 'objeto': 'cita médica', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'un paciente registrado llama por teléfono', 'when': 'la recepcionista agenda la cita con su cédula', 'then': 'la cita aparece en la cuenta del paciente'},
        ],
    },
    {
        'id': 'RF-014', 'modulo': 'Recepción', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'marcamos cuando el paciente ya llegó para que el doctor sepa',
        'ears': 'Cuando el paciente se presente en recepción, el sistema deberá permitir a la recepcionista registrar su llegada y notificar al médico.',
        'patron': 'Dirigido por evento', 'prioridad': 'Should', 'estado': 'En revisión',
        'actor': 'Recepcionista', 'accion': 'registrar', 'objeto': 'llegada del paciente', 'condicion': 'paciente en recepción',
        'defectos': [],
        'criterios': [
            {'given': 'un paciente con cita a las 10:00', 'when': 'la recepcionista marca "Llegó"', 'then': 'el médico ve al paciente en su lista de espera'},
        ],
    },
    {
        'id': 'RF-015', 'modulo': 'Reportes', 'tipo': 'Funcional', 'categoria': 'Adecuación funcional',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'queremos saber cuántos pacientes faltan',
        'ears': 'El sistema deberá generar un reporte mensual de inasistencias agrupado por médico.',
        'patron': 'Ubicuo', 'prioridad': 'Could', 'estado': 'Borrador',
        'actor': 'Administrador', 'accion': 'generar', 'objeto': 'reporte de inasistencias', 'condicion': '—',
        'defectos': [
            {'tipo': 'Incompletitud', 'termino': 'cuántos pacientes faltan', 'detalle': 'No define el período ni el criterio de agrupación.', 'severidad': 'Media'},
        ],
        'criterios': [],
    },
    {
        'id': 'RF-016', 'modulo': 'Seguridad', 'tipo': 'Funcional', 'categoria': 'Seguridad',
        'fuente': FUENTE_NOTAS,
        'origen': 'cada uno entra con su propio usuario',
        'ears': 'El sistema deberá autenticar a los usuarios mediante correo electrónico y contraseña.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Sistema', 'accion': 'autenticar', 'objeto': 'usuarios', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'un usuario registrado', 'when': 'ingresa correo y contraseña válidos', 'then': 'accede a su panel según su rol'},
        ],
    },
    {
        'id': 'RF-017', 'modulo': 'Seguridad', 'tipo': 'Funcional', 'categoria': 'Seguridad',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'la recepcionista no debe ver los diagnósticos',
        'ears': 'El sistema deberá restringir el acceso a la información clínica de los pacientes únicamente a usuarios con rol Médico.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Observado',
        'actor': 'Sistema', 'accion': 'restringir', 'objeto': 'información clínica', 'condicion': '—',
        'defectos': [
            {'tipo': 'Incompletitud', 'termino': 'diagnósticos', 'detalle': 'No enumera qué datos se consideran información clínica.', 'severidad': 'Media'},
        ],
        'criterios': [
            {'given': 'una recepcionista con sesión iniciada', 'when': 'abre la ficha de un paciente', 'then': 'no ve diagnósticos ni recetas'},
        ],
    },
    {
        'id': 'RNF-004', 'modulo': 'Plataforma', 'tipo': 'No funcional', 'categoria': 'Fiabilidad',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'que funcione siempre, todo el día',
        'ears': 'El sistema deberá estar disponible el 99,5 % del tiempo mensual, excluyendo mantenimientos programados.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Aprobado',
        'actor': 'Sistema', 'accion': 'estar disponible', 'objeto': 'servicio', 'condicion': '—',
        'defectos': [
            {'tipo': 'Ambigüedad', 'termino': 'siempre', 'detalle': 'Absoluto no alcanzable; se reemplazó por un porcentaje de disponibilidad (resuelto).', 'severidad': 'Baja'},
        ],
        'criterios': [
            {'given': 'un mes de operación', 'when': 'se mide el tiempo en línea', 'then': 'es igual o mayor a 99,5 %'},
        ],
    },
    {
        'id': 'RNF-005', 'modulo': 'Agendamiento', 'tipo': 'No funcional', 'categoria': 'Usabilidad',
        'fuente': FUENTE_ENTREVISTA,
        'origen': 'que sea fácil de usar, vienen muchas personas mayores',
        'ears': 'El sistema deberá permitir que un paciente nuevo agende una cita en un máximo de 5 pasos y 3 minutos.',
        'patron': 'Ubicuo', 'prioridad': 'Should', 'estado': 'En revisión',
        'actor': 'Sistema', 'accion': 'permitir', 'objeto': 'agendamiento', 'condicion': '—',
        'defectos': [
            {'tipo': 'Ambigüedad', 'termino': 'fácil de usar', 'detalle': 'Término subjetivo sin criterio medible.', 'severidad': 'Alta'},
        ],
        'criterios': [
            {'given': 'un usuario de 65 años sin experiencia previa', 'when': 'agenda su primera cita', 'then': 'lo logra en ≤ 5 pasos y ≤ 3 minutos'},
        ],
    },
    {
        'id': 'RNF-006', 'modulo': 'Plataforma', 'tipo': 'No funcional', 'categoria': 'Compatibilidad',
        'fuente': FUENTE_NOTAS,
        'origen': 'que funcione en cualquier navegador',
        'ears': 'El sistema deberá funcionar en las dos últimas versiones de Chrome, Firefox, Edge y Safari.',
        'patron': 'Ubicuo', 'prioridad': 'Should', 'estado': 'Aprobado',
        'actor': 'Sistema', 'accion': 'funcionar', 'objeto': 'navegadores', 'condicion': '—',
        'defectos': [],
        'criterios': [
            {'given': 'la última versión de Safari', 'when': 'el paciente agenda una cita', 'then': 'el proceso se completa sin errores visuales'},
        ],
    },
    {
        'id': 'RNF-007', 'modulo': 'Plataforma', 'tipo': 'No funcional', 'categoria': 'Fiabilidad',
        'fuente': FUENTE_NOTAS,
        'origen': 'no se puede perder la información de las citas',
        'ears': 'El sistema deberá realizar una copia de seguridad diaria de la base de datos y conservarla durante 30 días.',
        'patron': 'Ubicuo', 'prioridad': 'Must', 'estado': 'Borrador',
        'actor': 'Sistema', 'accion': 'respaldar', 'objeto': 'base de datos', 'condicion': '—',
        'defectos': [],
        'criterios': [],
    },
]

# Los 8 primeros requisitos provienen de la minuta de reunión
for _r in REQUISITOS:
    _r.setdefault('fuente', FUENTE_MINUTA)
REQUISITOS.sort(key=lambda r: (r['id'].split('-')[0], int(r['id'].split('-')[1])))

GLOSARIO = [
    {'termino': 'Cita médica', 'definicion': 'Reserva de un horario de atención con un médico de una especialidad.'},
    {'termino': 'Inasistencia', 'definicion': 'Estado de una cita cuyo paciente no se presentó a la hora agendada.'},
    {'termino': 'Agenda', 'definicion': 'Conjunto de citas asignadas a un médico en un período.'},
    {'termino': 'Especialidad', 'definicion': 'Área médica a la que pertenece un médico (p. ej. Cardiología).'},
]

OBSERVACIONES = [
    {'requisito': 'RNF-001', 'autor': 'María Fernanda León', 'iniciales': 'ML', 'fecha': 'Hoy, 09:30', 'texto': '¿Los 2 segundos aplican también en horas pico? Confirmar número de usuarios concurrentes.', 'estado': 'Abierta'},
    {'requisito': 'RF-002', 'autor': 'María Fernanda León', 'iniciales': 'ML', 'fecha': 'Ayer, 18:10', 'texto': 'Agregar que el correo incluya un enlace para cancelar la cita.', 'estado': 'Abierta'},
    {'requisito': 'RF-003', 'autor': 'María Fernanda León', 'iniciales': 'ML', 'fecha': '02/10/2026', 'texto': 'Separar la vista diaria y semanal fue correcto. Aprobado.', 'estado': 'Resuelta'},
]

HISTORIAL = [
    {'fecha': 'Hoy, 10:40', 'usuario': 'Daniela Torres', 'accion': 'Aceptó la sugerencia EARS de RF-001'},
    {'fecha': 'Hoy, 09:30', 'usuario': 'María Fernanda León', 'accion': 'Observó RNF-001'},
    {'fecha': 'Ayer, 18:10', 'usuario': 'María Fernanda León', 'accion': 'Comentó RF-002'},
    {'fecha': 'Ayer, 16:05', 'usuario': 'Daniela Torres', 'accion': 'Ejecutó el pipeline (fases 1–3)'},
    {'fecha': 'Ayer, 16:02', 'usuario': 'Daniela Torres', 'accion': 'Cargó minuta_reunion_28-09.txt'},
]

METRICAS = {
    'total_proyectos': 4,
    'total_requisitos': 82,
    'porcentaje_aprobados': 52,
    'defectos_abiertos': 19,
    'por_estado': {'labels': ['Aprobado', 'En revisión', 'Observado', 'Borrador'], 'datos': [43, 15, 11, 13]},
    'por_categoria': {
        'labels': ['Adecuación funcional', 'Eficiencia de desempeño', 'Seguridad', 'Usabilidad', 'Fiabilidad', 'Compatibilidad', 'Mantenibilidad', 'Portabilidad'],
        'datos': [51, 8, 9, 6, 4, 2, 1, 1],
    },
    'por_defecto': {'labels': ['Ambigüedad', 'No verificable', 'Incompletitud', 'Multiplicidad'], 'datos': [21, 14, 9, 5]},
}

# --- Catálogos (Administrador) ---

PLANTILLAS_EARS = [
    {'patron': 'Ubicuo', 'plantilla': 'El <sistema> deberá <respuesta>.', 'ejemplo': 'El sistema deberá registrar la fecha de cada cita.'},
    {'patron': 'Dirigido por evento', 'plantilla': 'Cuando <disparador>, el <sistema> deberá <respuesta>.', 'ejemplo': 'Cuando el paciente agende, el sistema deberá enviar un correo.'},
    {'patron': 'Dirigido por estado', 'plantilla': 'Mientras <estado>, el <sistema> deberá <respuesta>.', 'ejemplo': 'Mientras la cita esté pendiente, el sistema deberá permitir cancelarla.'},
    {'patron': 'No deseado', 'plantilla': 'Si <condición no deseada>, entonces el <sistema> deberá <respuesta>.', 'ejemplo': 'Si el pago falla, entonces el sistema deberá liberar el horario.'},
    {'patron': 'Opcional', 'plantilla': 'Donde <característica incluida>, el <sistema> deberá <respuesta>.', 'ejemplo': 'Donde exista módulo de reportes, el sistema deberá exportar a PDF.'},
    {'patron': 'Complejo', 'plantilla': 'Mientras <estado>, cuando <disparador>, el <sistema> deberá <respuesta>.', 'ejemplo': 'Mientras haya conexión, cuando se confirme la cita, el sistema deberá sincronizar la agenda.'},
]

TAXONOMIA_ISO25010 = [
    {'caracteristica': 'Adecuación funcional', 'subcaracteristicas': ['Completitud funcional', 'Corrección funcional', 'Pertinencia funcional']},
    {'caracteristica': 'Eficiencia de desempeño', 'subcaracteristicas': ['Comportamiento temporal', 'Utilización de recursos', 'Capacidad']},
    {'caracteristica': 'Compatibilidad', 'subcaracteristicas': ['Coexistencia', 'Interoperabilidad']},
    {'caracteristica': 'Usabilidad', 'subcaracteristicas': ['Reconocibilidad', 'Aprendizaje', 'Operabilidad', 'Protección ante errores', 'Estética', 'Accesibilidad']},
    {'caracteristica': 'Fiabilidad', 'subcaracteristicas': ['Madurez', 'Disponibilidad', 'Tolerancia a fallos', 'Recuperabilidad']},
    {'caracteristica': 'Seguridad', 'subcaracteristicas': ['Confidencialidad', 'Integridad', 'No repudio', 'Responsabilidad', 'Autenticidad']},
    {'caracteristica': 'Mantenibilidad', 'subcaracteristicas': ['Modularidad', 'Reusabilidad', 'Analizabilidad', 'Modificabilidad', 'Capacidad de prueba']},
    {'caracteristica': 'Portabilidad', 'subcaracteristicas': ['Adaptabilidad', 'Instalabilidad', 'Reemplazabilidad']},
]

REGLAS_LEXICAS = [
    {'id': 'RL-01', 'tipo': 'Ambigüedad', 'patron': 'rápido, fácil, amigable, adecuado, eficiente', 'accion': 'Solicitar métrica cuantificable', 'activa': True},
    {'id': 'RL-02', 'tipo': 'No verificable', 'patron': 'mucho, poco, suficiente, bastante', 'accion': 'Solicitar umbral numérico', 'activa': True},
    {'id': 'RL-03', 'tipo': 'Incompletitud', 'patron': 'etc., entre otros, y/o, TBD', 'accion': 'Solicitar enumeración cerrada', 'activa': True},
    {'id': 'RL-04', 'tipo': 'Multiplicidad', 'patron': 'Más de un verbo principal coordinado con "y"', 'accion': 'Sugerir división del requisito', 'activa': True},
    {'id': 'RL-05', 'tipo': 'Ambigüedad', 'patron': 'debería, podría, sería bueno', 'accion': 'Reemplazar por "deberá"', 'activa': True},
    {'id': 'RL-06', 'tipo': 'Ambigüedad', 'patron': 'normalmente, generalmente, a veces', 'accion': 'Solicitar condición explícita', 'activa': False},
]


# --- Cifras del proyecto 1 calculadas a partir de sus requisitos (evita números desfasados) ---
def _contar(campo, valor):
    return sum(1 for r in REQUISITOS if r[campo] == valor)


_con_defectos = [r for r in REQUISITOS if r['defectos']]
PROYECTOS[0]['requisitos'] = len(REQUISITOS)
PROYECTOS[0]['aprobados'] = _contar('estado', 'Aprobado')
FASES_PIPELINE[1]['resultado'] = f"{_contar('tipo', 'Funcional')} funcionales · {_contar('tipo', 'No funcional')} no funcionales"
FASES_PIPELINE[2]['resultado'] = f"{sum(len(r['defectos']) for r in _con_defectos)} defectos en {len(_con_defectos)} requisitos"
FASES_PIPELINE[3]['resultado'] = f"{len(REQUISITOS) - _contar('estado', 'Borrador')} de {len(REQUISITOS)} validados por el analista"
PENDIENTES_REVISION = _contar('estado', 'En revisión') + _contar('estado', 'Observado')
