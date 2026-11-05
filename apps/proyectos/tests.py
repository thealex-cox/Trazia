"""
Pruebas de la Parte 2: proyectos, visibilidad por rol y gestión del equipo.

Ejecutar:  python manage.py test apps.proyectos
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from apps.core.models import RegistroActividad
from apps.cuentas.roles import ADMINISTRADOR, ANALISTA, REVISOR

from .models import Cliente, Proyecto, ProyectoMiembro, RolMiembro


def crear_usuario(username, rol, nombre=''):
    usuario = get_user_model().objects.create_user(username=username, password='x', first_name=nombre)
    usuario.groups.add(Group.objects.get_or_create(name=rol)[0])
    return usuario


class ProyectosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.analista2 = crear_usuario('analista2', ANALISTA, 'Carlos')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'

    def crear_proyecto(self, usuario=None, **datos):
        self.client.force_login(usuario or self.analista)
        datos = {'nombre': 'Sistema de citas', 'cliente_nombre': 'Clínica San Rafael',
                 'descripcion': 'Agendamiento', 'analista': self.analista.pk,
                 'revisor': self.revisor.pk, **datos}
        return self.client.post(reverse('proyectos:crear'), datos)

    # --- Crear ---

    def test_analista_crea_proyecto_con_codigo_equipo_e_historial(self):
        respuesta = self.crear_proyecto()
        proyecto = Proyecto.objects.get()
        self.assertRedirects(respuesta, reverse('proyectos:detalle', args=[proyecto.pk]))
        self.assertEqual(proyecto.codigo, 'PRY-001')
        self.assertEqual(proyecto.creado_por, self.analista)
        self.assertEqual(proyecto.cliente.nombre, 'Clínica San Rafael')
        roles = dict(proyecto.proyectomiembro_set.values_list('usuario__username', 'rol_en_proyecto'))
        self.assertEqual(roles, {'analista': RolMiembro.ANALISTA, 'revisor': RolMiembro.REVISOR})
        self.assertTrue(RegistroActividad.objects.filter(proyecto=proyecto, accion='crear_proyecto').exists())

    def test_codigos_consecutivos_y_cliente_sin_duplicar(self):
        self.crear_proyecto()
        self.crear_proyecto(nombre='Otro', cliente_nombre='clínica san rafael')
        self.assertEqual(list(Proyecto.objects.values_list('codigo', flat=True)), ['PRY-001', 'PRY-002'])
        self.assertEqual(Cliente.objects.count(), 1)

    def test_revisor_no_puede_crear(self):
        respuesta = self.crear_proyecto(usuario=self.revisor)
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Proyecto.objects.exists())

    def test_formulario_invalido_reabre_modal(self):
        respuesta = self.crear_proyecto(nombre='')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context['abrir_modal'])
        self.assertFalse(Proyecto.objects.exists())

    def test_nuevo_proyecto_desde_el_panel_abre_el_formulario(self):
        self.client.force_login(self.analista)
        panel = self.client.get(reverse('core:dashboard')).content.decode()
        self.assertIn(reverse('proyectos:lista') + '?nuevo=1', panel)
        lista = self.client.get(reverse('proyectos:lista') + '?nuevo=1').content.decode()
        self.assertIn("getOrCreateInstance('#modalProyecto').show()", lista)
        # Sin el parámetro, la lista no abre el formulario
        lista = self.client.get(reverse('proyectos:lista')).content.decode()
        self.assertNotIn("getOrCreateInstance('#modalProyecto').show()", lista)

    # --- Visibilidad ---

    def test_cada_usuario_ve_solo_sus_proyectos(self):
        self.crear_proyecto()                                  # analista + revisor
        self.crear_proyecto(nombre='Farmacia', analista=self.analista2.pk, revisor='')
        visibles = {}
        for usuario in (self.admin, self.analista, self.analista2, self.revisor):
            self.client.force_login(usuario)
            visibles[usuario.username] = {p.nombre for p in self.client.get(reverse('proyectos:lista')).context['proyectos']}
        self.assertEqual(visibles['admin'], {'Sistema de citas', 'Farmacia'})
        self.assertEqual(visibles['analista'], {'Sistema de citas'})
        self.assertEqual(visibles['analista2'], {'Farmacia'})
        self.assertEqual(visibles['revisor'], {'Sistema de citas'})

    def test_detalle_de_proyecto_ajeno_responde_404(self):
        self.crear_proyecto(analista=self.analista2.pk, revisor='')
        proyecto = Proyecto.objects.get()
        self.client.force_login(self.revisor)
        self.assertEqual(self.client.get(reverse('proyectos:detalle', args=[proyecto.pk])).status_code, 404)

    def test_filtros_de_la_lista(self):
        self.crear_proyecto()
        self.crear_proyecto(nombre='Farmacia', cliente_nombre='FarmaPlus', analista=self.analista2.pk)
        self.client.force_login(self.admin)
        url = reverse('proyectos:lista')
        nombres = lambda r: [p.nombre for p in r.context['proyectos']]  # noqa: E731
        self.assertEqual(nombres(self.client.get(url, {'q': 'farma'})), ['Farmacia'])
        self.assertEqual(nombres(self.client.get(url, {'q': 'CLINICA'})), ['Sistema de citas'])  # sin tilde
        self.assertEqual(nombres(self.client.get(url, {'analista': self.analista.pk})), ['Sistema de citas'])
        self.assertEqual(nombres(self.client.get(url, {'estado': 'aprobado'})), [])

    def test_detalle_recuerda_proyecto_actual_en_menu(self):
        self.crear_proyecto()
        proyecto = Proyecto.objects.get()
        self.client.get(reverse('proyectos:detalle', args=[proyecto.pk]))
        respuesta = self.client.get(reverse('core:dashboard'))
        self.assertEqual(respuesta.context['proyecto_actual'], proyecto)
        self.assertContains(respuesta, reverse('proyectos:ingesta', args=[proyecto.pk]))

    # --- Editar y equipo ---

    def test_editar_proyecto(self):
        self.crear_proyecto()
        proyecto = Proyecto.objects.get()
        self.client.post(reverse('proyectos:editar', args=[proyecto.pk]),
                         {'nombre': 'Citas v2', 'cliente_nombre': 'Nuevo cliente', 'descripcion': ''})
        proyecto.refresh_from_db()
        self.assertEqual((proyecto.nombre, proyecto.cliente.nombre), ('Citas v2', 'Nuevo cliente'))

    def test_agregar_y_quitar_miembro(self):
        self.crear_proyecto(revisor='')
        proyecto = Proyecto.objects.get()
        self.client.post(reverse('proyectos:agregar_miembro', args=[proyecto.pk]), {'usuario': self.revisor.pk})
        miembro = ProyectoMiembro.objects.get(proyecto=proyecto, usuario=self.revisor)
        self.assertEqual(miembro.rol_en_proyecto, RolMiembro.REVISOR)
        self.client.post(reverse('proyectos:quitar_miembro', args=[proyecto.pk, miembro.pk]))
        self.assertFalse(ProyectoMiembro.objects.filter(pk=miembro.pk).exists())

    def test_no_se_puede_quitar_al_unico_analista(self):
        self.crear_proyecto()
        proyecto = Proyecto.objects.get()
        miembro = ProyectoMiembro.objects.get(proyecto=proyecto, usuario=self.analista)
        self.client.post(reverse('proyectos:quitar_miembro', args=[proyecto.pk, miembro.pk]))
        self.assertTrue(ProyectoMiembro.objects.filter(pk=miembro.pk).exists())

    def test_revisor_miembro_no_puede_gestionar_equipo(self):
        self.crear_proyecto()
        proyecto = Proyecto.objects.get()
        self.client.force_login(self.revisor)
        respuesta = self.client.post(reverse('proyectos:agregar_miembro', args=[proyecto.pk]),
                                     {'usuario': self.analista2.pk})
        self.assertEqual(respuesta.status_code, 403)
