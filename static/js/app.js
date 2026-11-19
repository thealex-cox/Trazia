// Interacciones de interfaz (sin lógica de negocio)
document.querySelectorAll('[data-toggle-sidebar]').forEach(function (el) {
  el.addEventListener('click', function () {
    document.body.classList.toggle('sidebar-open');
  });
});
document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
  new bootstrap.Tooltip(el);
});

// Abre la pestaña indicada en la URL (p. ej. /catalogos/#reglas)
if (location.hash) {
  var pestana = document.querySelector('[data-bs-toggle="tab"][data-bs-target="' + location.hash + '"]');
  if (pestana) { bootstrap.Tab.getOrCreateInstance(pestana).show(); }
}

// Confirmación con un modal en lugar del confirm() del navegador.
// Uso, en el <form> o en el botón concreto que lo envía:
//   data-confirmar="Mensaje" data-confirmar-titulo="¿Título?" data-confirmar-boton="Sí, eliminar"
//   data-confirmar-tipo="aviso"   (opcional: amarillo, para acciones que no borran; por defecto «peligro», rojo)
// Se escucha en fase de captura para frenar el envío antes que los demás manejadores de submit.
(function () {
  var elemento, modal, aceptado = null, pendiente = null;
  var TIPOS = {
    peligro: {color: 'danger', icono: 'bi-trash3', boton: 'btn-danger'},
    aviso: {color: 'warning', icono: 'bi-exclamation-triangle', boton: 'btn-warning'}
  };

  function crear() {
    elemento = document.createElement('div');
    elemento.className = 'modal fade';
    elemento.tabIndex = -1;
    elemento.setAttribute('aria-hidden', 'true');
    elemento.innerHTML =
      '<div class="modal-dialog modal-dialog-centered"><div class="modal-content border-0 shadow">' +
      '<div class="modal-body text-center p-4">' +
      '<div class="mx-auto mb-3 rounded-circle d-flex align-items-center justify-content-center confirmar-circulo" style="width:64px;height:64px">' +
      '<i class="fs-2 confirmar-icono"></i></div>' +
      '<h5 class="mb-2 confirmar-titulo"></h5><p class="text-muted mb-0 confirmar-texto"></p></div>' +
      '<div class="modal-footer border-0 justify-content-center pt-0 pb-4">' +
      '<button type="button" class="btn btn-light border px-4" data-bs-dismiss="modal">Cancelar</button>' +
      '<button type="button" class="btn px-4 confirmar-si"></button></div></div></div>';
    document.body.appendChild(elemento);
    modal = bootstrap.Modal.getOrCreateInstance(elemento);
    elemento.querySelector('.confirmar-si').addEventListener('click', function () {
      if (!pendiente) return;
      aceptado = pendiente.form;
      modal.hide();
      var form = pendiente.form, boton = pendiente.boton;
      pendiente = null;
      form.requestSubmit ? form.requestSubmit(boton || undefined) : form.submit();
    });
    elemento.addEventListener('shown.bs.modal', function () { elemento.querySelector('.confirmar-si').focus(); });
  }

  document.addEventListener('submit', function (e) {
    var form = e.target, boton = e.submitter;
    // El botón que envía manda sobre el formulario (p. ej. «Aceptar sugerencia» dentro de un form con varios botones)
    var origen = (boton && boton.dataset && typeof boton.dataset.confirmar !== 'undefined') ? boton : form;
    if (!origen.dataset || typeof origen.dataset.confirmar === 'undefined') return;
    if (aceptado === form) { aceptado = null; return; }   // segundo envío, ya confirmado
    e.preventDefault();
    e.stopImmediatePropagation();
    if (!elemento) crear();
    var d = origen.dataset, tipo = TIPOS[d.confirmarTipo] || TIPOS.peligro;
    elemento.querySelector('.confirmar-circulo').className =
      'mx-auto mb-3 rounded-circle d-flex align-items-center justify-content-center confirmar-circulo ' +
      'bg-' + tipo.color + '-subtle text-' + tipo.color;
    elemento.querySelector('.confirmar-icono').className = 'fs-2 confirmar-icono bi ' + (d.confirmarIcono || tipo.icono);
    elemento.querySelector('.confirmar-titulo').textContent = d.confirmarTitulo || '¿Estás seguro?';
    elemento.querySelector('.confirmar-texto').textContent = d.confirmar;
    var si = elemento.querySelector('.confirmar-si');
    si.className = 'btn px-4 confirmar-si ' + tipo.boton;
    si.textContent = d.confirmarBoton || 'Sí, continuar';
    pendiente = {form: form, boton: boton};
    modal.show();
  }, true);
})();

// Indicador de "procesando" para acciones lentas (pipeline con Claude, regenerar, generar SRS).
// Uso: data-procesando="Texto del aviso" en el <form> o en el botón concreto que lo dispara.
// Muestra un spinner en el botón, un aviso debajo y evita el doble envío.
document.querySelectorAll('form').forEach(function (form) {
  form.addEventListener('submit', function (e) {
    if (e.defaultPrevented) return;                       // p. ej. canceló un confirm()
    var boton = e.submitter;
    var aviso = (boton && boton.dataset.procesando) || form.dataset.procesando;
    if (!aviso) return;
    if (typeof form.dataset.avisoDinamico !== 'undefined' && window[form.dataset.avisoDinamico]) {
      aviso = window[form.dataset.avisoDinamico](form) || aviso;
    }
    // Un botón deshabilitado no envía su name/value: se copia en un campo oculto
    if (boton && boton.name) {
      var oculto = document.createElement('input');
      oculto.type = 'hidden'; oculto.name = boton.name; oculto.value = boton.value;
      form.appendChild(oculto);
    }
    form.querySelectorAll('button, input[type=submit]').forEach(function (b) { b.disabled = true; });
    if (boton) {
      boton.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Procesando…';
    }
    var nota = document.createElement('div');
    nota.className = 'alert alert-info small py-2 mt-2 mb-0 procesando';
    nota.setAttribute('role', 'status');
    nota.innerHTML = '<span class="spinner-grow spinner-grow-sm me-1"></span> ';
    nota.appendChild(document.createTextNode(aviso));
    (boton && boton.closest('.d-flex')) ? boton.closest('.d-flex').after(nota) : form.appendChild(nota);
  });
});

// Evita el doble envío de cualquier formulario POST (un doble clic registraba la acción dos veces).
// Va en document para correr después de los confirm() y de los envíos por fetch, que cancelan el evento.
document.addEventListener('submit', function (e) {
  var form = e.target;
  if (e.defaultPrevented || (form.method || '').toLowerCase() !== 'post') return;
  if (form.dataset.enviado) { e.preventDefault(); return; }
  form.dataset.enviado = '1';
});
// Al volver con «Atrás» la página puede venir de la caché: se liberan los formularios
window.addEventListener('pageshow', function (e) {
  if (e.persisted) document.querySelectorAll('form[data-enviado]').forEach(function (f) { delete f.dataset.enviado; });
});

// Formularios en un modal: un enlace con data-modal-remoto abre su formulario sin salir de la página.
// La vista responde el contenido del modal o, al guardar, {"url": ...} (ver apps/core/modal.py).
// Si algo falla, se sigue el enlace o se envía el formulario como siempre.
(function () {
  var enlaces = document.querySelectorAll('[data-modal-remoto]');
  if (!enlaces.length) return;
  var elemento = document.createElement('div');
  elemento.className = 'modal fade';
  elemento.tabIndex = -1;
  elemento.innerHTML = '<div class="modal-dialog modal-dialog-centered modal-dialog-scrollable modal-lg"></div>';
  document.body.appendChild(elemento);
  var dialogo = elemento.firstChild;
  var modal = bootstrap.Modal.getOrCreateInstance(elemento);
  var cabeceras = {'X-Requested-With': 'XMLHttpRequest'};

  function mostrar(html) {
    dialogo.innerHTML = html;
    var form = dialogo.querySelector('form');
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var boton = form.querySelector('button.btn-primary');
      boton.disabled = true;
      boton.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Guardando…';
      fetch(form.action, {method: 'POST', body: new FormData(form), headers: cabeceras})
        .then(function (r) {
          if (!r.ok) throw new Error(r.status);
          var json = (r.headers.get('Content-Type') || '').indexOf('application/json') === 0;
          return json ? r.json() : r.text();
        })
        .then(function (respuesta) {
          if (typeof respuesta === 'string') { mostrar(respuesta); return; }  // volvió con errores
          // Se recarga la misma página (conserva los filtros) salvo que pida otra o una pestaña concreta
          var destino = new URL(respuesta.url, location.href);
          if (destino.pathname !== location.pathname || destino.hash) history.replaceState(null, '', destino);
          location.reload();
        })
        .catch(function () { form.submit(); });
    });
    var primero = form.querySelector('input:not([type=hidden]):not([type=checkbox]), select, textarea');
    if (primero) elemento.addEventListener('shown.bs.modal', function () { primero.focus(); }, {once: true});
  }

  enlaces.forEach(function (enlace) {
    enlace.addEventListener('click', function (e) {
      e.preventDefault();
      fetch(enlace.href, {headers: cabeceras})
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
        .then(function (html) { mostrar(html); modal.show(); })
        .catch(function () { location.href = enlace.href; });
    });
  });
})();

// Campanita: al abrirla, los avisos dejan de contar como nuevos (se quita el número;
// el resaltado de los nuevos se mantiene mientras la lista siga abierta).
(function () {
  var avisos = document.getElementById('avisos');
  if (!avisos) return;
  avisos.addEventListener('shown.bs.dropdown', function () {
    var numero = avisos.querySelector('.avisos-n');
    if (!numero) return;
    var token = avisos.querySelector('[name=csrfmiddlewaretoken]').value;
    fetch(avisos.dataset.url, {method: 'POST', headers: {'X-CSRFToken': token}})
      .then(function (r) { if (r.ok) numero.remove(); });
  });
})();

// Si el navegador devuelve la página desde caché (botón Atrás), se reactivan los botones
window.addEventListener('pageshow', function (e) {
  if (!e.persisted) return;
  document.querySelectorAll('.procesando').forEach(function (n) { n.remove(); });
  document.querySelectorAll('form button[disabled]').forEach(function (b) { b.disabled = false; });
});

// Campos de clave: el ojito muestra u oculta el texto y el otro botón lo copia. Se delega en el documento
// porque los formularios de los modales llegan después de cargar la página.
document.addEventListener('click', function (e) {
  var ver = e.target.closest('[data-ver-clave]');
  if (ver) {
    var campo = document.getElementById(ver.dataset.verClave);
    var oculto = campo.type === 'password';
    campo.type = oculto ? 'text' : 'password';
    ver.querySelector('i').className = oculto ? 'bi bi-eye-slash' : 'bi bi-eye';
    ver.title = oculto ? 'Ocultar' : 'Ver';
    return;
  }
  var copiar = e.target.closest('[data-copiar]');
  if (!copiar) return;
  var texto = document.getElementById(copiar.dataset.copiar).value;
  if (!texto) return;
  var icono = copiar.querySelector('i');
  function listo() {
    icono.className = 'bi bi-check2 text-success';
    copiar.title = 'Copiada';
    setTimeout(function () { icono.className = 'bi bi-clipboard'; copiar.title = 'Copiar'; }, 1500);
  }
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(texto).then(listo);
  } else {  // http sin localhost: método antiguo
    var temporal = document.createElement('textarea');
    temporal.value = texto;
    document.body.appendChild(temporal);
    temporal.select();
    document.execCommand('copy');
    temporal.remove();
    listo();
  }
});

// Aviso de cierre de sesión por inactividad (apps/cuentas/sesion.py).
// Consulta cuánto le queda a la sesión sin renovarla; 2 minutos antes del cierre ofrece «Seguir conectado».
// Si otra pestaña tuvo actividad, la consulta lo nota y vuelve a esperar.
(function () {
  var cuerpo = document.body;
  if (!cuerpo.dataset.sesionEstado) return;
  var AVISO = 120, temporizador = null, cuenta = null, modal = null, elemento = null;
  var token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';

  function irAlLogin() {
    location.href = cuerpo.dataset.sesionLogin + '?inactividad=1&next=' + encodeURIComponent(location.pathname + location.search);
  }

  function programar(restante) {
    clearTimeout(temporizador);
    temporizador = setTimeout(consultar, Math.max(restante - AVISO, 5) * 1000);
  }

  function consultar() {
    fetch(cuerpo.dataset.sesionEstado, {headers: {'X-Requested-With': 'XMLHttpRequest'}, credentials: 'same-origin'})
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.activa || d.restante <= 0) return irAlLogin();
        if (d.restante > AVISO + 5) { ocultar(); return programar(d.restante); }
        mostrar(d.restante);
      })
      .catch(function () { programar(AVISO + 60); });  // sin red: se vuelve a intentar
  }

  function crear() {
    elemento = document.createElement('div');
    elemento.className = 'modal fade';
    elemento.tabIndex = -1;
    elemento.setAttribute('aria-labelledby', 'sesionTitulo');
    elemento.innerHTML =
      '<div class="modal-dialog modal-dialog-centered"><div class="modal-content border-0 shadow">' +
      '<div class="modal-body text-center p-4">' +
      '<div class="mx-auto mb-3 rounded-circle d-flex align-items-center justify-content-center bg-warning-subtle text-warning" style="width:64px;height:64px">' +
      '<i class="bi bi-hourglass-split fs-2"></i></div>' +
      '<h5 class="mb-2" id="sesionTitulo">¿Sigues ahí?</h5>' +
      '<p class="text-muted mb-0" role="timer" aria-live="polite">Por seguridad, tu sesión se cerrará en <strong class="sesion-segundos"></strong> por inactividad.</p></div>' +
      '<div class="modal-footer border-0 justify-content-center pt-0 pb-4">' +
      '<a href="' + cuerpo.dataset.sesionLogout + '" class="btn btn-light border px-4 sesion-salir">Cerrar sesión</a>' +
      '<button type="button" class="btn btn-primary px-4 sesion-seguir">Seguir conectado</button></div></div></div>';
    document.body.appendChild(elemento);
    modal = bootstrap.Modal.getOrCreateInstance(elemento, {backdrop: 'static', keyboard: false});
    elemento.querySelector('.sesion-seguir').addEventListener('click', renovar);
    elemento.querySelector('.sesion-salir').addEventListener('click', function (e) {
      // Cerrar sesión de Django es un POST
      e.preventDefault();
      var f = document.createElement('form');
      f.method = 'post'; f.action = this.href;
      f.innerHTML = '<input type="hidden" name="csrfmiddlewaretoken" value="' + token + '">';
      document.body.appendChild(f); f.submit();
    });
  }

  function mostrar(restante) {
    if (!elemento) crear();
    var fin = Date.now() + restante * 1000, texto = elemento.querySelector('.sesion-segundos');
    clearInterval(cuenta);
    function pintar() {
      var s = Math.max(0, Math.round((fin - Date.now()) / 1000));
      texto.textContent = Math.floor(s / 60) + ':' + ('0' + s % 60).slice(-2);
      if (s <= 0) { clearInterval(cuenta); consultar(); }
    }
    pintar();
    cuenta = setInterval(pintar, 1000);
    modal.show();
  }

  function ocultar() { clearInterval(cuenta); if (modal) modal.hide(); }

  function renovar() {
    fetch(cuerpo.dataset.sesionRenovar, {method: 'POST', credentials: 'same-origin',
                                         headers: {'X-CSRFToken': token, 'X-Requested-With': 'XMLHttpRequest'}})
      .then(function (r) { return r.json(); })
      .then(function (d) { if (!d.activa) return irAlLogin(); ocultar(); programar(d.restante); })
      .catch(irAlLogin);
  }

  programar(parseInt(cuerpo.dataset.sesionRestante, 10) || AVISO + 60);
})();

// Tema claro / oscuro / del sistema. El <head> ya lo aplicó antes de pintar; aquí se cambia y se recuerda.
// Al cambiar se avisa con el evento «trazia:tema» para que los gráficos se vuelvan a pintar.
(function () {
  var raiz = document.documentElement, sistema = window.matchMedia('(prefers-color-scheme: dark)');
  var ICONOS = {claro: 'bi-sun', oscuro: 'bi-moon-stars', sistema: 'bi-circle-half'};

  function aplicar(tema) {
    var oscuro = tema === 'oscuro' || (tema === 'sistema' && sistema.matches);
    raiz.setAttribute('data-bs-theme', oscuro ? 'dark' : 'light');
    raiz.setAttribute('data-tema', tema);
    document.querySelectorAll('.tema-opcion').forEach(function (b) {
      var activo = b.dataset.tema === tema;
      b.classList.toggle('active', activo);
      b.setAttribute('aria-pressed', activo ? 'true' : 'false');
    });
    var icono = document.querySelector('[data-tema-icono]');
    if (icono) icono.className = 'bi ' + ICONOS[tema];
    document.dispatchEvent(new CustomEvent('trazia:tema', {detail: {oscuro: oscuro}}));
  }

  document.querySelectorAll('.tema-opcion').forEach(function (b) {
    b.addEventListener('click', function () {
      try { if (b.dataset.tema === 'sistema') localStorage.removeItem('trazia-tema'); else localStorage.setItem('trazia-tema', b.dataset.tema); } catch (e) {}
      aplicar(b.dataset.tema);
    });
  });
  // Si sigue al sistema y este cambia (p. ej. modo nocturno automático), se acompaña
  sistema.addEventListener('change', function () { if (raiz.getAttribute('data-tema') === 'sistema') aplicar('sistema'); });
  aplicar(raiz.getAttribute('data-tema') || 'sistema');
})();

// Colores de los gráficos (Chart.js) según el tema: textos, rejilla y bordes salen de las variables CSS.
window.trazia = window.trazia || {};
window.trazia.coloresGrafico = function () {
  var css = getComputedStyle(document.documentElement);
  return {texto: css.getPropertyValue('--muted').trim(), fuerte: css.getPropertyValue('--text').trim(),
          rejilla: css.getPropertyValue('--border').trim(), superficie: css.getPropertyValue('--surface').trim()};
};
document.addEventListener('trazia:tema', function () {
  if (!window.Chart) return;
  var c = window.trazia.coloresGrafico();
  Chart.defaults.color = c.texto;
  Object.values(Chart.instances).forEach(function (grafico) {
    Object.values(grafico.options.scales || {}).forEach(function (eje) {
      if (eje.grid && eje.grid.display !== false) eje.grid.color = c.rejilla;
      if (eje.ticks) eje.ticks.color = c.texto;
    });
    if (grafico.options.plugins && grafico.options.plugins.legend && grafico.options.plugins.legend.labels) {
      grafico.options.plugins.legend.labels.color = c.texto;
    }
    grafico.data.datasets.forEach(function (d) { if (grafico.config.type === 'doughnut') d.borderColor = c.superficie; });
    grafico.update('none');
  });
});

// Accesibilidad: los íconos de Bootstrap Icons son decorativos (el texto o el aria-label del botón dice qué
// hacen), así que se ocultan a los lectores de pantalla; también en lo que se carga después (modales).
(function () {
  function ocultar(raiz) {
    (raiz.querySelectorAll ? raiz : document).querySelectorAll('i.bi:not([aria-hidden])').forEach(function (i) {
      i.setAttribute('aria-hidden', 'true');
    });
  }
  ocultar(document);
  // El enlace activo del menú se anuncia como «página actual»
  document.querySelectorAll('.sidebar-nav a.active').forEach(function (a) { a.setAttribute('aria-current', 'page'); });
  new MutationObserver(function (cambios) {
    cambios.forEach(function (c) { c.addedNodes.forEach(function (n) { if (n.nodeType === 1) ocultar(n); }); });
  }).observe(document.body, {childList: true, subtree: true});
})();
