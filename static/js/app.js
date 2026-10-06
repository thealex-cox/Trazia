// Interacciones de interfaz (sin lógica de negocio)
document.querySelectorAll('[data-toggle-sidebar]').forEach(function (el) {
  el.addEventListener('click', function () {
    document.body.classList.toggle('sidebar-open');
  });
});
document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
  new bootstrap.Tooltip(el);
});
