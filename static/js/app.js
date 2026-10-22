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
