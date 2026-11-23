"""
Pruebas de la Parte 2: proyectos, visibilidad por rol y gestión del equipo.

Ejecutar:  python manage.py test apps.proyectos
"""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.catalogos.models import FuncionRevision
from apps.core.models import RegistroActividad
from apps.cuentas.roles import ADMINISTRADOR, ANALISTA, REVISOR

from .models import Cliente, Proyecto, ProyectoMiembro, RolMiembro, SituacionProyecto, filtro_situacion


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
        """
        Crea el proyecto como `usuario` (por defecto el Administrador, el único que puede). Si no se indica
        usuario, después queda conectado el analista líder, que es quien trabaja en el proyecto.
        """
        self.client.force_login(usuario or self.admin)
        datos = {'nombre': 'Sistema de citas', 'cliente_nombre': 'Clínica San Rafael',
                 'descripcion': 'Agendamiento', 'analista': self.analista.pk,
                 'revisores': [self.revisor.pk], 'fecha_inicio': timezone.localdate().isoformat(), **datos}
        respuesta = self.client.post(reverse('proyectos:crear'), datos)
        if usuario is None:
            self.client.force_login(self.analista)
        return respuesta

    # --- Crear ---

    def test_admin_crea_proyecto_con_codigo_equipo_e_historial(self):
        respuesta = self.crear_proyecto()
        proyecto = Proyecto.objects.get()
        self.assertRedirects(respuesta, reverse('proyectos:detalle', args=[proyecto.pk]), fetch_redirect_response=False)
        self.assertEqual(proyecto.codigo, 'PRY-001')
        self.assertEqual(proyecto.creado_por, self.admin)
        self.assertEqual(proyecto.cliente.nombre, 'Clínica San Rafael')
        roles = dict(proyecto.proyectomiembro_set.values_list('usuario__username', 'rol_en_proyecto'))
        self.assertEqual(roles, {'analista': RolMiembro.ANALISTA, 'revisor': RolMiembro.REVISOR})
        self.assertTrue(RegistroActividad.objects.filter(proyecto=proyecto, accion='crear_proyecto').exists())

    def test_crear_con_varios_analistas_y_revisores_cada_uno_con_su_funcion(self):
        tecnica, _ = FuncionRevision.objects.get_or_create(nombre='Técnica (prueba)')
        revisor2 = crear_usuario('revisor2', REVISOR, 'Jorge')
        analista3 = crear_usuario('analista3', ANALISTA, 'Lucía')
        self.crear_proyecto(analistas=[self.analista2.pk, analista3.pk, self.analista.pk],  # el líder también marcado
                            revisores=[self.revisor.pk, revisor2.pk], **{f'funcion_{revisor2.pk}': tecnica.pk})
        miembros = {m.usuario.username: m for m in Proyecto.objects.get().proyectomiembro_set.select_related('usuario')}
        self.assertEqual(set(miembros), {'analista', 'analista2', 'analista3', 'revisor', 'revisor2'})
        self.assertEqual([u for u, m in miembros.items() if m.es_lider], ['analista'])  # sin duplicar al líder
        self.assertIsNone(miembros['revisor'].funcion_revision)  # sin función elegida = General
        self.assertEqual(miembros['revisor2'].funcion_revision, tecnica)
        self.assertEqual(miembros['analista2'].rol_en_proyecto, RolMiembro.ANALISTA)

    def test_funcion_inexistente_se_rechaza(self):
        respuesta = self.crear_proyecto(usuario=self.admin, **{f'funcion_{self.revisor.pk}': 99999})
        self.assertIn('revisores', respuesta.context['form'].errors)
        self.assertFalse(Proyecto.objects.exists())

    def test_formulario_con_errores_conserva_el_equipo_marcado(self):
        respuesta = self.crear_proyecto(usuario=self.admin, nombre='', analistas=[self.analista2.pk])
        filas = {f['usuario'].username: f['marcado'] for f in respuesta.context['form'].filas_analistas}
        self.assertTrue(filas['analista2'])
        self.assertFalse(filas['analista'])

    def test_un_revisor_que_no_es_revisor_se_rechaza(self):
        respuesta = self.crear_proyecto(usuario=self.admin, revisores=[self.analista2.pk])
        self.assertIn('revisores', respuesta.context['form'].errors)
        self.assertFalse(Proyecto.objects.exists())

    def test_codigos_consecutivos_y_cliente_sin_duplicar(self):
        self.crear_proyecto()
        self.crear_proyecto(nombre='Otro', cliente_nombre='clínica san rafael')
        self.assertEqual(list(Proyecto.objects.values_list('codigo', flat=True)), ['PRY-001', 'PRY-002'])
        self.assertEqual(Cliente.objects.count(), 1)

    def test_analista_y_revisor_no_pueden_crear(self):
        for usuario in (self.analista, self.revisor):
            respuesta = self.crear_proyecto(usuario=usuario)
            self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Proyecto.objects.exists())

    def test_analista_no_ve_el_boton_nuevo_proyecto(self):
        self.client.force_login(self.analista)
        for url in (reverse('core:dashboard'), reverse('proyectos:lista')):
            pagina = self.client.get(url)
            self.assertNotContains(pagina, 'Nuevo proyecto')
            self.assertNotContains(pagina, reverse('proyectos:crear'))

    def test_formulario_invalido_reabre_modal(self):
        respuesta = self.crear_proyecto(usuario=self.admin, nombre='')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context['abrir_modal'])
        self.assertFalse(Proyecto.objects.exists())

    def test_nuevo_proyecto_desde_el_panel_abre_el_formulario(self):
        self.client.force_login(self.admin)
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
        self.crear_proyecto(nombre='Farmacia', analista=self.analista2.pk, revisores=[])
        visibles = {}
        for usuario in (self.admin, self.analista, self.analista2, self.revisor):
            self.client.force_login(usuario)
            visibles[usuario.username] = {p.nombre for p in self.client.get(reverse('proyectos:lista')).context['proyectos']}
        self.assertEqual(visibles['admin'], {'Sistema de citas', 'Farmacia'})
        self.assertEqual(visibles['analista'], {'Sistema de citas'})
        self.assertEqual(visibles['analista2'], {'Farmacia'})
        self.assertEqual(visibles['revisor'], {'Sistema de citas'})

    def test_detalle_de_proyecto_ajeno_responde_404(self):
        self.crear_proyecto(analista=self.analista2.pk, revisores=[])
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
                         {'nombre': 'Citas v2', 'cliente_nombre': 'Nuevo cliente', 'descripcion': '',
                          'fecha_inicio': proyecto.fecha_inicio.isoformat()})
        proyecto.refresh_from_db()
        self.assertEqual((proyecto.nombre, proyecto.cliente.nombre), ('Citas v2', 'Nuevo cliente'))

    def test_agregar_y_quitar_miembro(self):
        self.crear_proyecto(revisores=[])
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


class FechasProyectoTests(TestCase):
    """Fecha de inicio, fin estimada, cierre y la situación que se calcula con ellas."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cls.cliente = Cliente.objects.create(nombre='Clínica')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.client.force_login(self.analista)
        self.hoy = timezone.localdate()

    def proyecto(self, codigo, inicio=0, fin=None, cierre=None):
        """Fechas como días desde hoy (negativo = pasado)."""
        dia = lambda n: None if n is None else self.hoy + timedelta(days=n)
        proyecto = Proyecto.objects.create(
            codigo=codigo, nombre=codigo, cliente=self.cliente, creado_por=self.analista,
            fecha_inicio=dia(inicio), fecha_fin_estimada=dia(fin), fecha_cierre=dia(cierre))
        ProyectoMiembro.objects.create(proyecto=proyecto, usuario=self.analista, rol_en_proyecto=RolMiembro.ANALISTA)
        return proyecto

    def crear(self, **datos):
        datos = {'nombre': 'Citas', 'cliente_nombre': 'Clínica', 'analista': self.analista.pk,
                 'fecha_inicio': self.hoy.isoformat(), **datos}
        self.client.force_login(self.admin)  # solo el Administrador crea proyectos
        respuesta = self.client.post(reverse('proyectos:crear'), datos)
        self.client.force_login(self.analista)
        return respuesta

    def test_crear_con_fechas(self):
        self.crear(fecha_inicio='2026-12-01', fecha_fin_estimada='2027-03-31')
        proyecto = Proyecto.objects.get()
        self.assertEqual(proyecto.fecha_inicio, date(2026, 12, 1))
        self.assertEqual(proyecto.fecha_fin_estimada, date(2027, 3, 31))
        self.assertIsNone(proyecto.fecha_cierre)

    def test_fecha_fin_es_opcional_y_inicio_obligatorio(self):
        self.crear(fecha_fin_estimada='')
        self.assertIsNone(Proyecto.objects.get().fecha_fin_estimada)
        respuesta = self.crear(nombre='Otro', fecha_inicio='')
        self.assertIn('fecha_inicio', respuesta.context['form'].errors)
        self.assertEqual(Proyecto.objects.count(), 1)

    def test_fin_anterior_al_inicio_se_rechaza(self):
        respuesta = self.crear(fecha_inicio='2026-12-01', fecha_fin_estimada='2026-11-30')
        self.assertIn('fecha_fin_estimada', respuesta.context['form'].errors)
        self.assertFalse(Proyecto.objects.exists())

    def test_la_base_de_datos_tambien_rechaza_fechas_invertidas(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.proyecto('PRY-001', inicio=5, fin=1)

    def test_editar_fechas(self):
        proyecto = self.proyecto('PRY-001')
        self.client.post(reverse('proyectos:editar', args=[proyecto.pk]), {
            'nombre': 'PRY-001', 'cliente_nombre': 'Clínica',
            'fecha_inicio': '2026-10-01', 'fecha_fin_estimada': '2026-12-15'})
        proyecto.refresh_from_db()
        self.assertEqual((proyecto.fecha_inicio, proyecto.fecha_fin_estimada), (date(2026, 10, 1), date(2026, 12, 15)))

    def test_situacion_segun_las_fechas(self):
        casos = {
            self.proyecto('PRY-001', inicio=10): SituacionProyecto.PLANIFICADO,
            self.proyecto('PRY-002', inicio=-10): SituacionProyecto.EN_CURSO,
            self.proyecto('PRY-003', inicio=-10, fin=0): SituacionProyecto.EN_CURSO,     # vence hoy
            self.proyecto('PRY-004', inicio=-10, fin=-1): SituacionProyecto.ATRASADO,
            self.proyecto('PRY-005', inicio=-10, fin=-1, cierre=-2): SituacionProyecto.FINALIZADO,
        }
        for proyecto, esperada in casos.items():
            with self.subTest(proyecto=proyecto.codigo):
                self.assertEqual(proyecto.situacion, esperada)
                # El filtro de la BD da el mismo resultado que la propiedad
                self.assertTrue(Proyecto.objects.filter(filtro_situacion(esperada), pk=proyecto.pk).exists())
                otras = [s for s in SituacionProyecto.values if s != esperada]
                for otra in otras:
                    self.assertFalse(Proyecto.objects.filter(filtro_situacion(otra), pk=proyecto.pk).exists())

    def test_dias_de_atraso(self):
        self.assertEqual(self.proyecto('PRY-001', inicio=-10, fin=-3).dias_atraso, 3)
        self.assertEqual(self.proyecto('PRY-002', inicio=-10, fin=4).dias_restantes, 4)
        self.assertIsNone(self.proyecto('PRY-003', inicio=-10, fin=-3, cierre=0).dias_restantes)

    def test_lista_filtra_por_situacion(self):
        self.proyecto('PRY-001', inicio=10)
        self.proyecto('PRY-002', inicio=-10, fin=-1)
        respuesta = self.client.get(reverse('proyectos:lista'), {'situacion': 'atrasado'})
        self.assertEqual([p.codigo for p in respuesta.context['proyectos']], ['PRY-002'])
        self.assertContains(respuesta, '1 día de atraso')
        # Un valor desconocido no filtra
        respuesta = self.client.get(reverse('proyectos:lista'), {'situacion': 'xyz'})
        self.assertEqual(len(respuesta.context['proyectos']), 2)
