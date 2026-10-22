// Asistente de ayuda con respuestas predefinidas (preguntas frecuentes).
// Explica conceptos y el uso de la plataforma; no consulta los datos de los proyectos.
(function () {
  const RESPUESTAS = [
    {
      claves: ['ears'],
      texto: 'EARS (Easy Approach to Requirements Syntax) es una sintaxis para redactar requisitos sin ambigüedad. Tiene 5 patrones:<br>' +
        '• <b>Ubicuo:</b> El sistema deberá…<br>• <b>Por evento:</b> Cuando…, el sistema deberá…<br>' +
        '• <b>Por estado:</b> Mientras…, el sistema deberá…<br>• <b>No deseado:</b> Si…, entonces el sistema deberá…<br>' +
        '• <b>Opcional:</b> Donde…, el sistema deberá…'
    },
    {
      claves: ['defecto', 'ambig', 'calidad', '29148'],
      texto: 'Según ISO/IEC/IEEE 29148 detecto 4 tipos de defectos:<br>' +
        '• <b>Ambigüedad:</b> términos vagos como «rápido» o «adecuado».<br>' +
        '• <b>No verificable:</b> sin umbral medible («mucho», «poco»).<br>' +
        '• <b>Incompletitud:</b> enumeraciones abiertas («etc.», «entre otros»).<br>' +
        '• <b>Multiplicidad:</b> varios requisitos en un solo enunciado.'
    },
    {
      claves: ['moscow', 'prioridad', 'priorizar'],
      texto: 'MoSCoW es una técnica de priorización:<br>• <b>Must:</b> imprescindible.<br>• <b>Should:</b> importante, no crítico.<br>' +
        '• <b>Could:</b> deseable si hay tiempo.<br>• <b>Won\'t:</b> fuera de esta versión.<br>Puedes cambiarla en el detalle de cada requisito.'
    },
    {
      claves: ['export', 'srs', 'pdf', 'docx', 'word', 'documento'],
      texto: 'Abre el proyecto y entra a <b>Documento SRS</b>. Elige la plantilla y las secciones, revisa la vista previa y pulsa ' +
        '<b>Generar DOCX y PDF</b>: se crea una versión (1.0, 1.1…) con ambos archivos. Si hay requisitos sin aprobar, sale como borrador; ' +
        'si todos están aprobados, el revisor puede aprobar el SRS.'
    },
    {
      claves: ['25010', 'iso', 'clasific', 'no funcional', 'categor'],
      texto: 'ISO/IEC 25010 define 8 características de calidad: Adecuación funcional, Eficiencia de desempeño, Compatibilidad, ' +
        'Usabilidad, Fiabilidad, Seguridad, Mantenibilidad y Portabilidad. Las uso para clasificar los requisitos no funcionales.'
    },
    {
      claves: ['given', 'gherkin', 'criterio', 'aceptaci'],
      texto: 'Los criterios Given-When-Then describen cómo verificar un requisito:<br>' +
        '<b>Dado</b> el paciente ha iniciado sesión,<br><b>Cuando</b> confirma una cita,<br><b>Entonces</b> recibe un correo de confirmación.'
    },
    {
      claves: ['pipeline', 'fase', 'proces'],
      texto: 'El pipeline tiene 6 fases: (1) extracción de entidades, (2) clasificación ISO/IEC 25010, (3) análisis de ambigüedad, ' +
        '(4) normalización EARS, (5) organización modular y (6) compilación documental. Las fases 1–4 se ejecutan con el botón ' +
        '<b>Ejecutar pipeline</b>; la 4 espera tu validación, la 5 se lanza con <b>Organizar requisitos</b> y la 6 al generar el SRS.'
    },
    {
      claves: ['cargar', 'subir', 'texto', 'archivo', 'ingesta'],
      texto: 'Abre el proyecto y entra a <b>Ingesta de texto</b>: pega el texto o sube archivos .txt/.md (máx. 5 MB, en español). ' +
        'Luego ve a <b>Pipeline NLP</b>, elige los textos y pulsa <b>Ejecutar pipeline</b>.'
    },
    {
      claves: ['revis', 'aprob', 'observ'],
      texto: 'Para enviar un requisito a revisión debe tener el enunciado EARS sin [marcadores], al menos un criterio Given-When-Then, ' +
        'módulo y prioridad. El revisor puede <b>aprobarlo</b> u <b>observarlo</b>; si lo observa, corriges, marcas la observación como ' +
        'resuelta y lo reenvías. Estados: Borrador → En revisión → Observado / Aprobado.'
    },
    {
      claves: ['rol', 'admin', 'analista', 'revisor', 'permiso', 'quién', 'quien'],
      texto: 'Hay 3 roles:<br>• <b>Administrador:</b> gestiona cuentas y catálogos; ve todos los proyectos.<br>' +
        '• <b>Analista:</b> crea proyectos, sube textos, ejecuta el pipeline, valida los requisitos y genera el SRS.<br>' +
        '• <b>Revisor:</b> aprueba u observa los requisitos y aprueba el SRS final.<br>' +
        'Más detalle en <a href="/ayuda/">Ayuda: roles</a>.'
    },
    {
      claves: ['hola', 'buenas', 'buenos'],
      texto: '¡Hola! ¿Sobre qué tema necesitas ayuda? Puedes usar las sugerencias de abajo.'
    },
    {
      claves: ['gracias'],
      texto: '¡Con gusto! Si tienes otra duda, aquí estaré.'
    }
  ];
  const RESPUESTA_DEFECTO = 'Aún estoy aprendiendo 🙂. Prueba preguntarme por EARS, defectos de calidad, MoSCoW, ISO/IEC 25010, el pipeline o cómo exportar el SRS.';

  const fab = document.getElementById('chatbotFab');
  const panel = document.getElementById('chatbot');
  const mensajes = document.getElementById('chatbotMensajes');
  const form = document.getElementById('chatbotForm');
  const input = document.getElementById('chatbotTexto');

  function alternar(abrir) {
    panel.classList.toggle('abierto', abrir);
    fab.classList.toggle('oculto', abrir);
    if (abrir) { fab.querySelector('.chatbot-fab-badge')?.remove(); input.focus(); }
  }

  function agregar(html, tipo) {
    const div = document.createElement('div');
    div.className = 'msg ' + tipo;
    div.innerHTML = html;
    mensajes.appendChild(div);
    mensajes.scrollTop = mensajes.scrollHeight;
    return div;
  }

  function buscarRespuesta(pregunta) {
    const p = pregunta.toLowerCase();
    const r = RESPUESTAS.find(function (item) {
      return item.claves.some(function (c) { return p.includes(c); });
    });
    return r ? r.texto : RESPUESTA_DEFECTO;
  }

  function enviar(texto) {
    texto = texto.trim();
    if (!texto) return;
    const seguro = document.createElement('span');
    seguro.textContent = texto;
    agregar(seguro.innerHTML, 'user');
    input.value = '';
    const escribiendo = agregar('<span class="typing"><i></i><i></i><i></i></span>', 'bot');
    setTimeout(function () {
      escribiendo.innerHTML = buscarRespuesta(texto);
      mensajes.scrollTop = mensajes.scrollHeight;
    }, 700);
  }

  fab.addEventListener('click', function () { alternar(true); });
  document.getElementById('chatbotCerrar').addEventListener('click', function () { alternar(false); });
  form.addEventListener('submit', function (e) { e.preventDefault(); enviar(input.value); });
  document.querySelectorAll('#chatbotSugerencias button').forEach(function (b) {
    b.addEventListener('click', function () { enviar(b.textContent); });
  });
})();
