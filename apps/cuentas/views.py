from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render
from django.utils.decorators import method_decorator

from .forms import LoginForm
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
        if not form.cleaned_data.get('recordar'):
            self.request.session.set_expiry(0)  # expira al cerrar el navegador
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto['cuentas_demo'] = CUENTAS_DEMO if settings.DEBUG else []
        return contexto


@acceso('usuarios')
def usuarios(request):
    lista = []
    for u in get_user_model().objects.prefetch_related('groups').order_by('id'):
        nombre = u.get_full_name() or u.username
        lista.append({
            'nombre': nombre,
            'usuario': u.username,
            'iniciales': ''.join(p[0] for p in nombre.split()[:2]).upper(),
            'correo': u.email,
            'rol': rol_de(u) or 'Sin rol',
            'activo': u.is_active,
            'ultimo_acceso': u.last_login,
        })
    matriz = [
        {'modulo': nombre, 'accesos': [rol in roles for rol in ROLES]}
        for nombre, roles in ACCESOS.values()
    ]
    return render(request, 'cuentas/usuarios.html', {
        'usuarios': lista,
        'roles': ROLES,
        'conteo': {rol: sum(1 for u in lista if u['rol'] == rol) for rol in ROLES},
        'matriz': matriz,
    })


def perfil(request):
    return render(request, 'cuentas/perfil.html')
