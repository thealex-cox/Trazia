import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import PasswordChangeForm
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_POST

from apps.core.actividad import registrar
from apps.core.busqueda import buscar_en
from apps.core.modal import es_modal, guardado

from . import bloqueo, sesion, solicitudes
from .forms import AsignarProyectosForm, FotoPerfilForm, LoginForm, PerfilForm, RegistroForm, UsuarioForm
from .models import EstadoSolicitud, Perfil, RolSolicitado, SolicitudCuenta, foto_url_de, perfil_de
from .roles import ACCESOS, ADMINISTRADOR, ANALISTA, REVISOR, ROLES, acceso, rol_de

# Cuentas creadas por "python manage.py crear_usuarios_demo" (solo se muestran con DEBUG=True)
CUENTAS_DEMO = [
    {'rol': ADMINISTRADOR, 'icono': 'bi-shield-lock', 'usuario': 'admin', 'clave': 'Admin2026!'},
    {'rol': ANALISTA, 'icono': 'bi-pencil-square', 'usuario': 'analista', 'clave': 'Analista2026!'},
    {'rol': REVISOR, 'icono': 'bi-eye', 'usuario': 'revisor', 'clave': 'Revisor2026!'},
]


@method_decorator(login_not_required, name='dispatch')
class LoginView(auth_views.LoginView):
    template_name = 'cuentas/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        recordar = bool(form.cleaned_data.get('recordar'))
        respuesta = super().form_valid(form)
        if not recordar:
            self.request.session.set_expiry(0)  # expira al cerrar el navegador
        self.request.session[sesion.RECORDAR] = recordar
        self.request.session[sesion.ULTIMA] = time.time()
        return respuesta

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto['cuentas_demo'] = CUENTAS_DEMO if settings.DEBUG else []
        contexto['por_inactividad'] = self.request.GET.get('inactividad') == '1'
        return contexto

    def form_invalid(self, form):
        # Cuenta que espera aprobación (o fue rechazada): se muestra su estado, no un error genérico
        if form.solicitud:
            self.request.session[SESION_SOLICITUD] = form.solicitud.pk
            return redirect('cuentas:solicitud_estado')
        return super().form_invalid(form)



SESION_SOLICITUD = 'solicitud_cuenta'


# --- Sesión: aviso de inactividad (static/js/app.js) ---

@login_not_required
def sesion_estado(request):
    """Cuántos segundos le quedan a la sesión. No cuenta como actividad (ver sesion.MiddlewareInactividad)."""
    if not request.user.is_authenticated:
        return JsonResponse({'activa': False, 'restante': 0})
    return JsonResponse({'activa': True, 'restante': sesion.restante_segundos(request)})


@require_POST
def sesion_renovar(request):
    """«Seguir conectado»: la petición misma ya renovó la actividad."""
    request.session[sesion.ULTIMA] = time.time()
    return JsonResponse({'activa': True, 'restante': sesion.restante_segundos(request)})


# --- Recuperar la contraseña por correo (vistas de Django con el diseño de Trazia) ---

class _ClaseFormulario:
    """Agrega la clase de Bootstrap a los campos del formulario."""

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for campo in form.fields.values():
            campo.widget.attrs.setdefault('class', 'form-control form-control-lg')
        return form


@method_decorator(login_not_required, name='dispatch')
class OlvideClaveView(_ClaseFormulario, auth_views.PasswordResetView):
    """
    Pide el correo y envía el enlace para elegir una contraseña nueva. Por seguridad siempre
    muestra el mismo mensaje, exista o no una cuenta con ese correo.
    """
    template_name = 'cuentas/clave_olvide.html'
    email_template_name = 'correos/clave.txt'
    html_email_template_name = 'correos/clave.html'
    subject_template_name = 'correos/clave_asunto.txt'
    success_url = reverse_lazy('cuentas:clave_enviada')
    extra_email_context = {'plataforma': 'Trazia', 'horas': settings.PASSWORD_RESET_TIMEOUT // 3600}

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        registrar(None, None, 'pedir_clave', f'Se pidió restablecer la contraseña de «{form.cleaned_data["email"]}»')
        return respuesta


@method_decorator(login_not_required, name='dispatch')
class ClaveEnviadaView(auth_views.PasswordResetDoneView):
    template_name = 'cuentas/clave_enviada.html'


@method_decorator(login_not_required, name='dispatch')
class ClaveNuevaView(_ClaseFormulario, auth_views.PasswordResetConfirmView):
    template_name = 'cuentas/clave_nueva.html'
    success_url = reverse_lazy('cuentas:clave_lista')

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        registrar(form.user, None, 'restablecer_clave', 'Restableció su contraseña con el enlace enviado al correo')
        return respuesta


@method_decorator(login_not_required, name='dispatch')
class ClaveListaView(auth_views.PasswordResetCompleteView):
    template_name = 'cuentas/clave_lista.html'


@login_not_required
def registro(request):
    if request.user.is_authenticated:
        return redirect('core:dashboard')
    form = RegistroForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        solicitud = form.save()
        solicitudes.avisar_nueva(solicitud)
        request.session[SESION_SOLICITUD] = solicitud.pk
        return redirect('cuentas:solicitud_estado')
    return render(request, 'cuentas/registro.html', {'form': form})


@login_not_required
def solicitud_estado(request):
    """Estado de la solicitud de quien se registró (o intentó entrar) en esta sesión del navegador."""
    solicitud = SolicitudCuenta.objects.filter(pk=request.session.get(SESION_SOLICITUD)).select_related('usuario').first()
    if solicitud is None:
        return redirect('cuentas:login')
    return render(request, 'cuentas/solicitud_estado.html', {'solicitud': solicitud, 'estados': EstadoSolicitud})


@acceso('usuarios')
@require_POST
def resolver_solicitud(request, pk):
    solicitud = get_object_or_404(SolicitudCuenta, pk=pk)
    nombre = solicitud.usuario.get_full_name() or solicitud.usuario.email
    try:
        if request.POST.get('accion') == 'aprobar':
            solicitudes.aprobar(solicitud, request.user, request.POST.get('rol', ''))
            registrar(request.user, None, 'aprobar_cuenta',
                      f'Aprobó la cuenta de {nombre} como {request.POST.get("rol")}')
            messages.success(request, f'Cuenta de {nombre} activada como {request.POST.get("rol")}. '
                                      'Ya puede iniciar sesión; recuerda asignarle sus proyectos.')
        else:
            solicitudes.rechazar(solicitud, request.user, request.POST.get('motivo', ''))
            registrar(request.user, None, 'rechazar_cuenta', f'Rechazó la solicitud de cuenta de {nombre}')
            messages.info(request, f'Solicitud de {nombre} rechazada.')
    except (solicitudes.SolicitudYaResuelta, ValueError) as error:
        messages.error(request, str(error))
    return redirect(reverse('cuentas:usuarios') + '#solicitudes')


def _contexto_usuarios(request, form):
    filtros = {k: request.GET.get(k, '').strip() for k in ('q', 'rol')}
    lista = []
    cuentas = (get_user_model().objects.prefetch_related('groups').select_related('perfil').order_by('first_name', 'username')
               .exclude(solicitud__estado__in=[EstadoSolicitud.PENDIENTE, EstadoSolicitud.RECHAZADA]))
    for u in cuentas:
        nombre = u.get_full_name() or u.username
        rol = rol_de(u) or 'Sin rol'
        if filtros['q'] and not buscar_en(f'{nombre} {u.username} {u.email}', filtros['q']):
            continue
        if filtros['rol'] and rol != filtros['rol']:
            continue
        lista.append({
            'pk': u.pk,
            'nombre': nombre,
            'usuario': u.username,
            'iniciales': ''.join(p[0] for p in nombre.split()[:2]).upper(),
            'foto': foto_url_de(u),
            'correo': u.email,
            'rol': rol,
            'activo': u.is_active,
            'ultimo_acceso': u.last_login,
            'proyectos': u.proyectos.count(),
            'es_yo': u.pk == request.user.pk,
            'bloqueada': bloqueo.esta_bloqueado(u),
        })
    todos = get_user_model().objects.prefetch_related('groups')
    matriz = [
        {'modulo': nombre, 'accesos': [rol in roles for rol in ROLES]}
        for nombre, roles in ACCESOS.values()
    ]
    return {
        'usuarios': lista,
        'filtros': filtros,
        'roles': ROLES,
        'conteo': {rol: sum(1 for u in todos if rol_de(u) == rol) for rol in ROLES},
        'matriz': matriz,
        'form': form,
        'solicitudes': solicitudes.pendientes(),
        'roles_solicitables': RolSolicitado.values,
    }


@acceso('usuarios')
@require_POST
def desbloquear(request, pk):
    """El administrador levanta el bloqueo por intentos fallidos antes de que venza."""
    usuario = get_object_or_404(get_user_model(), pk=pk)
    bloqueo.limpiar(usuario)
    nombre = usuario.get_full_name() or usuario.username
    registrar(request.user, None, 'desbloquear_cuenta', f'Desbloqueó el ingreso de {nombre}')
    messages.success(request, f'{nombre} ya puede volver a iniciar sesión.')
    return redirect('cuentas:usuarios')


@acceso('usuarios')
def usuarios(request):
    return render(request, 'cuentas/usuarios.html', _contexto_usuarios(request, UsuarioForm(actor=request.user)))


@acceso('usuarios')
@require_POST
def crear_usuario(request):
    form = UsuarioForm(request.POST, actor=request.user)
    if form.is_valid():
        usuario = form.save()
        registrar(request.user, None, 'crear_usuario',
                  f'Creó la cuenta «{usuario.username}» como {form.cleaned_data["rol"]}')
        messages.success(request, f'Cuenta «{usuario.username}» creada como {form.cleaned_data["rol"]}.')
        return redirect('cuentas:usuarios')
    contexto = _contexto_usuarios(request, form)
    contexto['abrir_modal'] = True
    return render(request, 'cuentas/usuarios.html', contexto)


@acceso('usuarios')
def editar_usuario(request, pk):
    usuario = get_object_or_404(get_user_model(), pk=pk)
    # En el modal, ids propios: la lista ya tiene el formulario de "Nuevo usuario" con los mismos campos
    form = UsuarioForm(request.POST if request.method == 'POST' else None, instance=usuario, actor=request.user,
                       auto_id='editar_%s' if es_modal(request) else 'id_%s')
    antes = {'rol': rol_de(usuario), 'activa': usuario.is_active}
    if request.method == 'POST' and form.is_valid():
        form.save()
        registrar(request.user, None, 'editar_usuario',
                  f'Editó la cuenta «{usuario.username}»{_cambios_de_cuenta(antes, form)}')
        messages.success(request, f'Cuenta «{usuario.username}» actualizada.')
        return guardado(request, redirect('cuentas:usuarios'))
    plantilla = 'cuentas/_modal_editar.html' if es_modal(request) else 'cuentas/usuario_form.html'
    return render(request, plantilla, {'form': form, 'usuario': usuario})


def _cambios_de_cuenta(antes, form):
    """Lo importante para auditar al editar una cuenta: rol, estado y contraseña."""
    datos, cambios = form.cleaned_data, []
    if datos.get('rol') and datos['rol'] != antes['rol']:
        cambios.append(f'rol {antes["rol"] or "sin rol"} → {datos["rol"]}')
    if datos.get('is_active') != antes['activa']:
        cambios.append('la activó' if datos.get('is_active') else 'la desactivó')
    if datos.get('password1'):
        cambios.append('cambió la contraseña')
    return f': {", ".join(cambios)}' if cambios else ''


@acceso('usuarios')
def asignar_proyectos(request, pk):
    usuario = get_object_or_404(get_user_model(), pk=pk)
    rol = rol_de(usuario)
    if rol not in (ANALISTA, REVISOR):
        messages.info(request, 'Los administradores ven todos los proyectos: no necesitan asignación.')
        return guardado(request, redirect('cuentas:usuarios'))
    form = AsignarProyectosForm(request.POST if request.method == 'POST' else None, usuario=usuario)
    if request.method == 'POST' and form.is_valid():
        elegidos = form.save(actor=request.user)
        nombre = usuario.get_full_name() or usuario.username
        messages.success(request, f'{nombre} participa ahora en {len(elegidos)} proyecto(s).')
        return guardado(request, redirect('cuentas:usuarios'))
    plantilla = 'cuentas/_modal_proyectos.html' if es_modal(request) else 'cuentas/asignar_proyectos.html'
    return render(request, plantilla, {'form': form, 'usuario': usuario, 'rol': rol})


def perfil(request):
    """
    Cada usuario edita su perfil: foto, datos personales y contraseña (formularios separados en la misma
    página; el campo oculto `accion` dice cuál se envió).
    """
    form_datos = PerfilForm(instance=request.user)
    form_clave = PasswordChangeForm(request.user)
    form_foto = FotoPerfilForm()
    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'clave':
            form_clave = PasswordChangeForm(request.user, request.POST)
            if form_clave.is_valid():
                form_clave.save()
                update_session_auth_hash(request, form_clave.user)  # no cerrar la sesión actual
                registrar(request.user, None, 'cambiar_clave', 'Cambió su contraseña')
                messages.success(request, 'Contraseña actualizada.')
                return redirect('cuentas:perfil')
        elif accion == 'foto':
            form_foto = FotoPerfilForm(request.POST, request.FILES)
            if form_foto.is_valid():
                form_foto.save(request.user)
                registrar(request.user, None, 'cambiar_foto', 'Actualizó su foto de perfil')
                messages.success(request, 'Foto de perfil actualizada.')
                return redirect('cuentas:perfil')
        elif accion == 'quitar_foto':
            perfil_de(request.user).quitar_foto()
            registrar(request.user, None, 'quitar_foto', 'Quitó su foto de perfil')
            messages.success(request, 'Foto de perfil eliminada. Se mostrarán tus iniciales.')
            return redirect('cuentas:perfil')
        else:
            form_datos = PerfilForm(request.POST, instance=request.user)
            if form_datos.is_valid():
                form_datos.save()
                registrar(request.user, None, 'editar_perfil', 'Actualizó sus datos personales')
                messages.success(request, 'Datos guardados.')
                return redirect('cuentas:perfil')
    for campo in form_clave.fields.values():
        campo.widget.attrs['class'] = 'form-control'
    from apps.core.models import RegistroActividad
    return render(request, 'cuentas/perfil.html', {
        'form_datos': form_datos,
        'form_clave': form_clave,
        'form_foto': form_foto,
        'perfil': perfil_de(request.user),
        'proyectos': request.user.proyectos.select_related('cliente').order_by('codigo'),
        'notas_memoria': request.user.memoria_asistente.all(),
        'actividad': RegistroActividad.objects.filter(usuario=request.user).select_related('proyecto')[:8],
    })


def foto(request, pk):
    """Foto de perfil de un usuario. Solo para quien tiene sesión (media/ no se publica)."""
    perfil = get_object_or_404(Perfil, usuario_id=pk)
    if not perfil.foto:
        raise Http404
    try:
        respuesta = FileResponse(perfil.foto.open('rb'), content_type='image/webp')
    except FileNotFoundError:
        raise Http404
    respuesta['Cache-Control'] = 'private, max-age=86400'  # la URL cambia (?v=) cuando cambia la foto
    return respuesta
