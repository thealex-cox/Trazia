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

// Si el navegador devuelve la página desde caché (botón Atrás), se reactivan los botones
window.addEventListener('pageshow', function (e) {
  if (!e.persisted) return;
  document.querySelectorAll('.procesando').forEach(function (n) { n.remove(); });
  document.querySelectorAll('form button[disabled]').forEach(function (b) { b.disabled = false; });
});
