// Panel del asistente virtual. Solo interfaz: las respuestas las arma el servidor (apps/asistente).
// - Envía cada pregunta a /asistente/enviar/ y muestra la respuesta (HTML ya escapado en el servidor).
// - Recuerda la conversación abierta mientras dure la pestaña (sessionStorage) para seguirla al cambiar de página.
// - El botón de reloj muestra las conversaciones anteriores; se pueden abrir o borrar.
(function () {
  const panel = document.getElementById('chatbot');
  if (!panel) return;
  const fab = document.getElementById('chatbotFab');
  const mensajes = document.getElementById('chatbotMensajes');
  const lista = document.getElementById('chatbotLista');
  const sugerencias = document.getElementById('chatbotSugerencias');
  const form = document.getElementById('chatbotForm');
  const input = document.getElementById('chatbotTexto');
  const titulo = document.getElementById('chatbotTitulo');
  const estado = document.getElementById('chatbotEstado');
  const token = panel.querySelector('[name=csrfmiddlewaretoken]').value;
  const url = panel.dataset;
  const TITULO = titulo.textContent;
  const CLAVE = 'trazia-conversacion';

  let conversacion = leer();
  let cargada = false;
  let ocupado = false;

  function leer() { try { return sessionStorage.getItem(CLAVE); } catch (e) { return null; } }
  function guardar(id) {
    conversacion = id ? String(id) : null;
    try { id ? sessionStorage.setItem(CLAVE, id) : sessionStorage.removeItem(CLAVE); } catch (e) { /* sin almacenamiento */ }
  }
  function conId(plantilla, id) { return plantilla.replace('/0/', '/' + id + '/'); }

  function pedir(ruta, datos) {
    const opciones = datos ? { method: 'POST', body: datos, headers: { 'X-CSRFToken': token } } : {};
    return fetch(ruta, opciones).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || 'No se pudo conectar con el asistente.');
        return j;
      });
    });
  }

  function agregar(html, tipo, extra) {
    const div = document.createElement('div');
    div.className = 'msg ' + tipo;
    div.innerHTML = html;
    if (extra && extra.consultas && extra.consultas.length) {
      const nota = document.createElement('div');
      nota.className = 'msg-consultas';
      nota.innerHTML = '<i class="bi bi-database"></i> ';
      nota.appendChild(document.createTextNode('Consultó: ' + extra.consultas.join(' · ')));
      div.appendChild(nota);
    }
    if (extra && extra.aviso) {
      const aviso = document.createElement('div');
      aviso.className = 'msg-aviso';
      aviso.textContent = extra.aviso;
      div.appendChild(aviso);
    }
    mensajes.appendChild(div);
    mensajes.scrollTop = mensajes.scrollHeight;
    return div;
  }

  function texto(t) { const s = document.createElement('span'); s.textContent = t; return s.innerHTML; }

  function bienvenida() {
    mensajes.innerHTML = '';
    agregar(document.getElementById('chatbotBienvenida').innerHTML.trim(), 'bot');
    titulo.textContent = TITULO;
    sugerencias.classList.remove('d-none');
  }

  function verConversacion() {
    lista.classList.add('d-none');
    mensajes.classList.remove('d-none');
    form.classList.remove('d-none');
  }

  function abrirConversacion(id) {
    verConversacion();
    mensajes.innerHTML = '<div class="text-center text-muted small py-4"><span class="spinner-border spinner-border-sm"></span></div>';
    return pedir(conId(url.urlConversacion, id)).then(function (c) {
      guardar(c.id);
      mensajes.innerHTML = '';
      titulo.textContent = c.titulo;
      sugerencias.classList.add('d-none');
      c.mensajes.forEach(function (m) { agregar(m.html, m.rol === 'user' ? 'user' : 'bot', m); });
    }).catch(function () { guardar(null); bienvenida(); });
  }

  function nueva() {
    guardar(null);
    verConversacion();
    bienvenida();
    input.focus();
  }

  function verHistorial() {
    mensajes.classList.add('d-none');
    form.classList.add('d-none');
    sugerencias.classList.add('d-none');
    lista.classList.remove('d-none');
    titulo.textContent = 'Conversaciones anteriores';
    lista.innerHTML = '<div class="text-center text-muted small py-4"><span class="spinner-border spinner-border-sm"></span></div>';
    pedir(url.urlLista).then(function (r) {
      lista.innerHTML = '';
      if (!r.conversaciones.length) {
        lista.innerHTML = '<div class="text-center text-muted small py-4">Todavía no tienes conversaciones guardadas.</div>';
      }
      r.conversaciones.forEach(function (c) {
        const fila = document.createElement('div');
        fila.className = 'chatbot-conv' + (String(c.id) === conversacion ? ' actual' : '');
        fila.innerHTML = '<button class="chatbot-conv-abrir"><strong></strong><small></small></button>' +
          '<button class="btn btn-sm chatbot-conv-borrar" title="Borrar conversación" aria-label="Borrar conversación"><i class="bi bi-trash"></i></button>';
        fila.querySelector('strong').textContent = c.titulo;
        fila.querySelector('small').textContent = c.fecha;
        fila.querySelector('.chatbot-conv-abrir').addEventListener('click', function () { abrirConversacion(c.id); });
        fila.querySelector('.chatbot-conv-borrar').addEventListener('click', function () {
          pedir(conId(url.urlEliminar, c.id), new FormData()).then(function () {
            fila.remove();
            if (String(c.id) === conversacion) guardar(null);
          });
        });
        lista.appendChild(fila);
      });
      const pie = document.createElement('div');
      pie.className = 'text-center text-muted small pt-2';
      pie.textContent = 'Se guardan tus últimas ' + r.limite + ' conversaciones.';
      lista.appendChild(pie);
    }).catch(function (e) { lista.innerHTML = '<div class="text-danger small p-3">' + texto(e.message) + '</div>'; });
  }

  function alternar(abrir) {
    panel.classList.toggle('abierto', abrir);
    fab.classList.toggle('oculto', abrir);
    if (!abrir) return;
    if (!cargada) {
      cargada = true;
      conversacion ? abrirConversacion(conversacion) : bienvenida();
    }
    input.focus();
  }

  function enviar(t) {
    t = t.trim();
    if (!t || ocupado) return;
    ocupado = true;
    verConversacion();
    sugerencias.classList.add('d-none');
    agregar(texto(t), 'user');
    input.value = '';
    const escribiendo = agregar('<span class="typing"><i></i><i></i><i></i></span>', 'bot');
    const datos = new FormData();
    datos.append('texto', t);
    if (conversacion) datos.append('conversacion', conversacion);
    pedir(url.urlEnviar, datos).then(function (r) {
      escribiendo.remove();
      guardar(r.conversacion.id);
      titulo.textContent = r.conversacion.titulo;
      estado.textContent = r.mensaje.con_ia ? 'Claude · consulta tus proyectos' : 'Preguntas frecuentes';
      agregar(r.mensaje.html, 'bot', { consultas: r.mensaje.consultas, aviso: r.aviso });
    }).catch(function (e) {
      escribiendo.remove();
      agregar(texto(e.message), 'bot', {});
    }).finally(function () { ocupado = false; input.focus(); });
  }

  fab.addEventListener('click', function () { alternar(true); });
  document.getElementById('chatbotCerrar').addEventListener('click', function () { alternar(false); });
  document.getElementById('chatbotNueva').addEventListener('click', nueva);
  document.getElementById('chatbotHistorial').addEventListener('click', verHistorial);
  form.addEventListener('submit', function (e) { e.preventDefault(); enviar(input.value); });
  sugerencias.querySelectorAll('button').forEach(function (b) {
    b.addEventListener('click', function () { enviar(b.textContent); });
  });
})();
