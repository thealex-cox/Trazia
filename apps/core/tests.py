"""
Pruebas de las notificaciones de la campanita.

Ejecutar:  python manage.py test apps.core
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.cuentas.roles import ADMINISTRADOR, ANALISTA, REVISOR
from apps.proyectos.models import Cliente, Proyecto, ProyectoMiembro, RolMiembro
from apps.proyectos.tests import crear_usuario
from apps.requisitos.tests import BaseRequisitos

from .actividad import registrar
from .avisos import avisos_de
from .models import RegistroActividad


class AvisosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cliente = Cliente.objects.create(nombre='Clínica')
        cls.proyecto = Proyecto.objects.create(codigo='PRY-001', nombre='Citas', cliente=cliente,
                                               creado_por=cls.analista)
        cls.ajeno = Proyecto.objects.create(codigo='PRY-002', nombre='Otro', cliente=cliente,
                                            creado_por=cls.analista)
        for usuario, rol in ((cls.analista, RolMiembro.ANALISTA), (cls.revisor, RolMiembro.REVISOR)):
            ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=usuario, rol_en_proyecto=rol)
        ProyectoMiembro.objects.create(proyecto=cls.ajeno, usuario=cls.analista, rol_en_proyecto=RolMiembro.ANALISTA)

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'

    def test_ve_lo_que_otros_hicieron_en_sus_proyectos(self):
        registrar(self.analista, self.proyecto, 'generar_srs', 'Generó la versión 1.0 del SRS (borrador)')
        registrar(self.analista, self.ajeno, 'generar_srs', 'Generó la versión 1.0 del SRS (borrador)')  # no es suyo
        registrar(self.revisor, self.proyecto, 'aprobar_srs', 'Aprobó la versión 1.0 del SRS')        # lo hizo él
        registrar(self.analista, self.proyecto, 'editar_ears', 'Editó el enunciado de RF-001')        # no avisa
        avisos, nuevos = avisos_de(self.revisor)
        self.assertEqual([a['descripcion'] for a in avisos], ['Generó la versión 1.0 del SRS (borrador)'])
        self.assertEqual(avisos[0]['url'], reverse('documentos:srs', args=[self.proyecto.pk]))
        self.assertEqual(nuevos, 1)

    def test_junta_acciones_seguidas_iguales(self):
        for codigo in ('RF-001', 'RF-002', 'RF-003'):
            registrar(self.analista, self.proyecto, 'enviar_revision', f'Envió {codigo} a revisión')
        avisos, nuevos = avisos_de(self.revisor)
        self.assertEqual(len(avisos), 1)
        self.assertEqual(avisos[0]['descripcion'], 'Envió 3 requisitos a revisión')
        self.assertEqual(avisos[0]['url'], reverse('revision:bandeja'))
        self.assertEqual(nuevos, 1)

    def test_no_junta_acciones_separadas_en_el_tiempo(self):
        viejo = registrar(self.analista, self.proyecto, 'enviar_revision', 'Envió RF-001 a revisión')
        RegistroActividad.objects.filter(pk=viejo.pk).update(creado_en=timezone.now() - timedelta(hours=2))
        registrar(self.analista, self.proyecto, 'enviar_revision', 'Envió RF-002 a revisión')
        self.assertEqual(len(avisos_de(self.revisor)[0]), 2)

    def test_abrir_la_campanita_los_marca_como_vistos(self):
        registrar(self.revisor, self.proyecto, 'observar_requisito', 'Observó RF-001')
        self.client.force_login(self.analista)
        pagina = self.client.get(reverse('core:dashboard'))
        self.assertContains(pagina, 'class="avisos-n">1<')
        self.assertContains(pagina, 'Observó RF-001')
        self.assertEqual(self.client.post(reverse('core:avisos_vistos')).status_code, 204)
        pagina = self.client.get(reverse('core:dashboard'))
        self.assertNotContains(pagina, 'class="avisos-n"')
        self.assertContains(pagina, 'Observó RF-001')  # sigue en la lista, ya no como nuevo
        # Lo que llega después vuelve a contar
        registrar(self.revisor, self.proyecto, 'aprobar_requisito', 'Aprobó RF-002')
        self.assertEqual(avisos_de(self.analista)[1], 1)

    def test_sin_avisos(self):
        self.client.force_login(self.revisor)
        self.assertContains(self.client.get(reverse('core:dashboard')), 'Sin novedades en tus proyectos.')


class BuscarTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        from apps.requisitos.models import Requisito
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cliente = Cliente.objects.create(nombre='Clínica San Rafael')
        cls.proyecto = Proyecto.objects.create(codigo='PRY-001', nombre='Citas médicas', cliente=cliente,
                                               creado_por=cls.analista)
        cls.ajeno = Proyecto.objects.create(codigo='PRY-002', nombre='Gimnasio', cliente=cliente,
                                            creado_por=cls.analista)
        ProyectoMiembro.objects.create(proyecto=cls.proyecto, usuario=cls.revisor, rol_en_proyecto=RolMiembro.REVISOR)
        Requisito.objects.create(proyecto=cls.proyecto, codigo='RF-001', tipo='funcional',
                                 enunciado_final='El sistema deberá enviar un recordatorio de la cita.')
        Requisito.objects.create(proyecto=cls.ajeno, codigo='RF-001', tipo='funcional',
                                 enunciado_final='El sistema deberá enviar un recordatorio del pago.')

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'
        self.client.force_login(self.revisor)

    def buscar(self, q):
        return self.client.get(reverse('core:buscar'), {'q': q})

    def test_la_barra_superior_lleva_al_buscador(self):
        self.assertContains(self.client.get(reverse('core:dashboard')),
                            f'action="{reverse("core:buscar")}"')

    def test_encuentra_requisitos_y_proyectos_visibles(self):
        respuesta = self.buscar('recordatorio')
        self.assertEqual([r.proyecto for r in respuesta.context['requisitos']], [self.proyecto])  # no el ajeno
        self.assertContains(respuesta, '<mark>recordatorio</mark>')
        self.assertContains(respuesta, reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))
        self.assertEqual(self.buscar('san rafael').context['proyectos'], [self.proyecto])
        # Sin tildes y con mayúsculas distintas
        respuesta = self.buscar('CLINICA')
        self.assertEqual(respuesta.context['proyectos'], [self.proyecto])
        self.assertContains(respuesta, '<mark>Clínica</mark>')
        self.assertEqual(len(self.buscar('medicas').context['proyectos']), 1)
        self.assertEqual(self.buscar('gimnasio').context['proyectos'], [])

    def test_busqueda_corta_o_sin_resultados(self):
        self.assertEqual(self.buscar('r').context['requisitos'], [])
        self.assertContains(self.buscar('zzz'), 'No se encontró nada')

    def test_el_texto_buscado_se_escapa(self):
        respuesta = self.buscar('<script>')
        self.assertNotContains(respuesta, '«<script>»')
        self.assertContains(respuesta, '&lt;script&gt;')


class AuditoriaTests(TestCase):
    """Módulo de auditoría: solo el Administrador lo ve, y la bitácora sobrevive a todo."""

    @classmethod
    def setUpTestData(cls):
        from apps.cuentas.roles import ADMINISTRADOR
        cls.admin = crear_usuario('jefe', ADMINISTRADOR, 'Roberto')
        cls.analista = crear_usuario('analista', ANALISTA, 'Daniela')
        cls.revisor = crear_usuario('revisor', REVISOR, 'María')
        cls.proyecto = Proyecto.objects.create(codigo='PRY-001', nombre='Citas', cliente=Cliente.objects.create(
            nombre='Clínica'), creado_por=cls.analista)

    def setUp(self):
        self.client.defaults['HTTP_HOST'] = 'localhost'

    def test_solo_el_administrador_entra(self):
        for usuario in (self.analista, self.revisor):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('core:auditoria')).status_code, 403)
            self.assertEqual(self.client.get(reverse('core:auditoria_csv')).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('core:auditoria')).status_code, 200)

    def test_registra_sesiones_con_ip_e_ingresos_fallidos(self):
        self.client.post(reverse('cuentas:login'), {'username': 'analista', 'password': 'mala'},
                         REMOTE_ADDR='10.0.0.7')
        fallido = RegistroActividad.objects.get(accion='ingreso_fallido')
        self.assertIsNone(fallido.usuario)
        self.assertIn('analista', fallido.descripcion)
        self.assertEqual(fallido.ip, '10.0.0.7')

        self.client.post(reverse('cuentas:login'), {'username': 'analista', 'password': 'x'}, REMOTE_ADDR='10.0.0.8')
        entrada = RegistroActividad.objects.get(accion='iniciar_sesion')
        self.assertEqual((entrada.usuario, entrada.ip), (self.analista, '10.0.0.8'))

    def test_registra_cambios_de_rol(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('cuentas:editar_usuario', args=[self.revisor.pk]), {
            'username': 'revisor', 'first_name': 'María', 'last_name': '', 'email': 'm@x.com',
            'is_active': 'on', 'rol': ANALISTA})
        registro = RegistroActividad.objects.get(accion='editar_usuario')
        self.assertEqual(registro.usuario, self.admin)
        self.assertIn(f'{REVISOR} → {ANALISTA}', registro.descripcion)

    def test_la_bitacora_sobrevive_a_eliminar_el_proyecto(self):
        registrar(self.analista, self.proyecto, 'crear_proyecto', 'Creó el proyecto PRY-001')
        self.client.force_login(self.admin)
        self.client.post(reverse('proyectos:eliminar', args=[self.proyecto.pk]), {'confirmacion': 'PRY-001'})
        self.assertFalse(Proyecto.objects.exists())
        creado = RegistroActividad.objects.get(accion='crear_proyecto')
        self.assertIsNone(creado.proyecto)
        self.assertEqual(creado.proyecto_codigo, 'PRY-001')
        self.assertTrue(RegistroActividad.objects.filter(accion='eliminar_proyecto', usuario=self.admin).exists())

        pagina = self.client.get(reverse('core:auditoria'), {'proyecto': 'PRY-001'})
        self.assertContains(pagina, 'Creó el proyecto PRY-001')

    def test_filtros_y_csv(self):
        registrar(self.analista, self.proyecto, 'aceptar_ears', 'Aceptó la sugerencia EARS de RF-001')
        registrar(self.revisor, self.proyecto, 'aprobar_requisito', 'Aprobó RF-001')
        self.client.force_login(self.admin)

        def tabla(**filtros):  # solo la tabla: la campanita del admin también muestra actividad
            pagina = self.client.get(reverse('core:auditoria'), filtros).context['pagina']
            return [r.descripcion for r in pagina]

        self.assertEqual(tabla(categoria='revision'), ['Aprobó RF-001'])
        self.assertEqual(tabla(usuario=self.analista.pk), ['Aceptó la sugerencia EARS de RF-001'])

        csv = self.client.get(reverse('core:auditoria_csv'), {'q': 'Aprobó'}).content.decode('utf-8-sig')
        self.assertIn('Aprobó RF-001', csv)
        self.assertIn('Revisión', csv)
        self.assertNotIn('Aceptó', csv)

    def test_nadie_la_edita_desde_el_admin_de_django(self):
        from django.contrib import admin
        modelo_admin = admin.site._registry[RegistroActividad]
        self.assertFalse(modelo_admin.has_change_permission(None))
        self.assertFalse(modelo_admin.has_delete_permission(None))


class CargarDemoTests(TestCase):
    """El proyecto demo recorre el flujo completo con tres revisores por función."""

    def test_demo_con_revision_por_funciones(self):
        import shutil
        import tempfile
        from io import StringIO

        from django.core.management import call_command
        from django.test import override_settings

        from apps.revision import flujo

        media = tempfile.mkdtemp()
        try:
            with override_settings(MEDIA_ROOT=media):
                call_command('cargar_demo', stdout=StringIO())
        finally:
            shutil.rmtree(media, ignore_errors=True)
        proyecto = Proyecto.objects.get()
        funciones = set(proyecto.proyectomiembro_set.filter(rol_en_proyecto=RolMiembro.REVISOR)
                        .values_list('funcion_revision__nombre', flat=True))
        self.assertEqual(funciones, {'Negocio', 'Técnica', 'Calidad (QA)'})
        self.assertEqual(proyecto.proyectomiembro_set.get(es_lider=True).usuario.username, 'analista')
        estados = list(proyecto.requisitos.values_list('estado', flat=True))
        self.assertEqual((estados.count('aprobado'), estados.count('observado'), estados.count('en_revision')),
                         (10, 1, 1))
        # El que quedó en revisión ya tiene Negocio y Técnica; le falta Calidad
        pendiente = proyecto.requisitos.get(estado='en_revision')
        self.assertEqual([f['aprobada'] for f in flujo.estado_revision(pendiente)], [True, True, False])


class MiTrabajoTests(BaseRequisitos):
    """Panel principal: la sección "Mi trabajo" cambia según el rol."""

    def tarjetas(self, usuario):
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse('core:dashboard'))
        self.assertEqual(respuesta.status_code, 200)
        trabajo = respuesta.context['mi_trabajo']
        return {t.etiqueta: t.valor for t in trabajo['tarjetas']}, trabajo, respuesta

    def test_analista_ve_sus_pendientes(self):
        tarjetas, _, _ = self.tarjetas(self.analista)
        self.assertEqual(tarjetas['Requisitos por validar'], 3)
        self.assertEqual(tarjetas['Listos para enviar'], 0)
        self.preparar()
        tarjetas, _, respuesta = self.tarjetas(self.analista)
        self.assertEqual((tarjetas['Requisitos por validar'], tarjetas['Listos para enviar']), (0, 3))
        self.assertContains(respuesta, 'Observaciones que te devolvieron')

    def test_revisor_ve_lo_que_espera_su_dictamen_y_el_analista_la_observacion(self):
        from apps.core.models import RegistroActividad
        self.preparar()
        self.enviar_todos()
        RegistroActividad.objects.filter(accion='enviar_revision', requisito__codigo='RF-001').update(
            creado_en=timezone.now() - timedelta(days=5))
        tarjetas, trabajo, respuesta = self.tarjetas(self.revisor)
        self.assertEqual(tarjetas['Esperan mi dictamen'], 3)
        self.assertEqual(tarjetas['Llevan más de 3 días'], 1)
        self.assertEqual(trabajo['listas'][0]['filas'][0]['titulo'][:6], 'RF-001')  # el más antiguo primero
        self.assertNotContains(respuesta, 'qué decidió el analista')  # gráfico propio del analista
        self.client.post(reverse('revision:observar', args=[self.proyecto.pk, 'RF-002']),
                         {'categoria': 'ambiguedad', 'texto': 'Precisa el plazo.'})
        tarjetas, _, _ = self.tarjetas(self.revisor)
        self.assertEqual((tarjetas['Esperan mi dictamen'], tarjetas['Observé este mes']), (2, 1))
        tarjetas, trabajo, _ = self.tarjetas(self.analista)
        self.assertEqual(tarjetas['Observaciones por resolver'], 1)
        self.assertEqual(trabajo['listas'][0]['filas'][0]['texto'], 'Precisa el plazo.')

    def test_administrador_ve_solicitudes_y_proyectos_atrasados(self):
        from apps.cuentas.models import SolicitudCuenta
        admin = crear_usuario('admin', ADMINISTRADOR, 'Roberto')
        pendiente = get_user_model().objects.create_user('nuevo', 'nuevo@x.ec', 'x', is_active=False)
        SolicitudCuenta.objects.create(usuario=pendiente, organizacion='UTM', rol_solicitado='Analista de requisitos')
        Proyecto.objects.filter(pk=self.proyecto.pk).update(
            fecha_inicio=timezone.localdate() - timedelta(days=30),
            fecha_fin_estimada=timezone.localdate() - timedelta(days=1))
        tarjetas, trabajo, respuesta = self.tarjetas(admin)
        self.assertEqual((tarjetas['Solicitudes de cuenta'], tarjetas['Proyectos atrasados']), (1, 1))
        self.assertEqual([l['id'] for l in trabajo['listas']], ['solicitudes-pendientes', 'proyectos-atrasados'])
        self.assertContains(respuesta, 'PRY-001 · Citas')


class IndicadoresTests(BaseRequisitos):
    """Indicadores del proceso: tiempos, rondas, defectos, IA y exportación por requisito."""

    def ciclo_completo(self):
        """RF-001 y RNF-001 se aprueban a la primera; RF-002 se observa, se corrige y se aprueba en la ronda 2."""
        self.preparar()
        self.enviar_todos()
        self.client.force_login(self.revisor)
        self.client.post(reverse('revision:observar', args=[self.proyecto.pk, 'RF-002']),
                         {'categoria': 'incompletitud', 'texto': 'Falta el contenido del correo.'})
        for codigo in ('RF-001', 'RNF-001'):
            self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, codigo]))
        self.client.force_login(self.analista)
        from apps.revision.models import Observacion
        observacion = Observacion.objects.get()
        self.client.post(reverse('revision:resolver_observacion', args=[self.proyecto.pk, 'RF-002', observacion.pk]))
        self.client.post(reverse('revision:enviar', args=[self.proyecto.pk, 'RF-002']))
        self.client.force_login(self.revisor)
        self.client.post(reverse('revision:aprobar', args=[self.proyecto.pk, 'RF-002']))

    def test_indicadores_de_un_ciclo_de_revision(self):
        from . import indicadores
        self.ciclo_completo()
        d = indicadores.calcular(Proyecto.objects.all())
        self.assertEqual((d['total_requisitos'], d['aprobados']), (3, 3))
        self.assertEqual(d['ciclo']['n'], 3)
        self.assertEqual(d['rondas']['primera_ronda'], 67)       # 2 de 3
        self.assertEqual(d['rondas']['reparto']['datos'], [2, 1])
        self.assertEqual(d['observaciones']['total'], 1)
        self.assertEqual(d['observaciones']['resolucion']['n'], 1)
        self.assertEqual(d['observaciones']['categorias']['labels'], ['Incompletitud'])
        general, = d['funciones']
        self.assertEqual((general['dictamenes'], general['aprobacion']), (4, 75))
        self.assertEqual(d['completitud']['con_criterios'], 100)
        self.assertTrue(d['modelos'])

    def test_pagina_filtro_por_proyecto_y_csv(self):
        self.ciclo_completo()
        respuesta = self.client.get(reverse('core:indicadores'))
        self.assertContains(respuesta, 'Aprobados en la primera ronda')
        self.assertContains(respuesta, '67%')
        otro = Proyecto.objects.create(codigo='PRY-002', nombre='Vacío', cliente=self.proyecto.cliente,
                                       creado_por=self.analista)
        ProyectoMiembro.objects.create(proyecto=otro, usuario=self.revisor, rol_en_proyecto=RolMiembro.REVISOR)
        self.assertContains(self.client.get(reverse('core:indicadores'), {'proyecto': otro.pk}),
                            'Los indicadores aparecerán cuando este proyecto tenga requisitos')
        csv = self.client.get(reverse('core:indicadores_csv'), {'proyecto': self.proyecto.pk})
        lineas = csv.content.decode('utf-8-sig').strip().splitlines()
        self.assertTrue(lineas[0].startswith('proyecto;codigo;tipo'))
        self.assertEqual(len(lineas), 4)
        rf002 = next(l for l in lineas if ';RF-002;' in l).split(';')
        self.assertEqual(rf002[6], '2')  # rondas_revision
        self.assertTrue(rf002[10])       # horas_hasta_aprobacion

    def test_duracion_legible(self):
        from .indicadores import duracion
        self.assertEqual((duracion(None), duracion(0.5), duracion(6.25), duracion(72)), ('—', '30 min', '6,2 h', '3,0 días'))
