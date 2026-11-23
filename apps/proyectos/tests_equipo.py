"""
Pruebas del equipo de analistas: analista líder y analistas a cargo de módulos.

Ejecutar:  python manage.py test apps.proyectos.tests_equipo
"""

from django.urls import reverse

from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import ADMINISTRADOR, ANALISTA
from apps.requisitos.models import Requisito
from apps.requisitos.tests import BaseRequisitos

from .models import Modulo, Proyecto, ProyectoMiembro, RolMiembro
from .permisos import es_lider, puede_editar_requisito
from .tests import crear_usuario


class EquipoAnalistasTests(BaseRequisitos):
    """Daniela es la líder; Carlos es un segundo analista. RF-001, RF-002 y RNF-001 del pipeline."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.proyecto.proyectomiembro_set.filter(usuario=cls.analista).update(es_lider=True)
        cls.analista2 = crear_usuario('carlos', ANALISTA, 'Carlos')
        cls.miembro2 = ProyectoMiembro.objects.create(
            proyecto=cls.proyecto, usuario=cls.analista2, rol_en_proyecto=RolMiembro.ANALISTA)

    def r(self, codigo):
        return Requisito.objects.select_related('proyecto', 'modulo').get(codigo=codigo)

    def organizado(self):
        """Los 3 requisitos listos (con módulo) y un módulo «Otro» sin requisitos."""
        self.preparar()
        self.otro = Modulo.objects.create(proyecto=self.proyecto, nombre='Otro')
        self.modulo_rf1 = self.r('RF-001').modulo
        self.assertIsNotNone(self.modulo_rf1)

    def asignar(self, *modulos):
        self.client.force_login(self.analista)
        self.client.post(reverse('proyectos:modulos_miembro', args=[self.proyecto.pk, self.miembro2.pk]),
                         {'modulos': [m.pk for m in modulos]})
        self.client.force_login(self.analista2)

    # --- Líder ---

    def test_quien_crea_el_proyecto_elige_al_lider(self):
        self.client.force_login(crear_usuario('roberto', ADMINISTRADOR))  # solo el Administrador crea proyectos
        self.client.post(reverse('proyectos:crear'), {
            'nombre': 'Otro', 'cliente_nombre': 'Clínica', 'analista': self.analista2.pk,
            'fecha_inicio': '2026-11-01'})
        proyecto = Proyecto.objects.get(nombre='Otro')
        self.assertTrue(proyecto.proyectomiembro_set.get(usuario=self.analista2).es_lider)

    def test_solo_el_lider_gestiona_el_equipo_organiza_y_genera_el_srs(self):
        self.client.force_login(self.analista2)
        otro = crear_usuario('ana', ANALISTA)
        respuesta = self.client.post(reverse('proyectos:agregar_miembro', args=[self.proyecto.pk]),
                                     {'usuario': otro.pk})
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.client.post(reverse('documentos:generar', args=[self.proyecto.pk]),
                                          {'numero': '1.0'}).status_code, 403)
        self.client.post(reverse('proyectos:organizar', args=[self.proyecto.pk]))
        self.assertFalse(self.proyecto.modulos.exists())
        pipeline = self.client.get(reverse('proyectos:pipeline', args=[self.proyecto.pk]))
        self.assertNotContains(pipeline, reverse('proyectos:organizar', args=[self.proyecto.pk]))

    def test_pasar_el_liderazgo(self):
        self.client.post(reverse('proyectos:hacer_lider', args=[self.proyecto.pk, self.miembro2.pk]))
        lideres = list(self.proyecto.proyectomiembro_set.filter(es_lider=True).values_list('usuario__username',
                                                                                            flat=True))
        self.assertEqual(lideres, ['carlos'])
        self.assertFalse(es_lider(self.analista, self.proyecto))
        # La exlíder ya no gestiona el equipo
        respuesta = self.client.post(reverse('proyectos:hacer_lider', args=[self.proyecto.pk, self.miembro2.pk]))
        self.assertEqual(respuesta.status_code, 403)

    def test_al_lider_no_se_le_quita_del_equipo(self):
        lider = self.proyecto.proyectomiembro_set.get(usuario=self.analista)
        self.client.post(reverse('proyectos:quitar_miembro', args=[self.proyecto.pk, lider.pk]))
        self.assertTrue(ProyectoMiembro.objects.filter(pk=lider.pk).exists())

    def test_sin_lider_todos_los_analistas_actuan_como_lider(self):
        """Proyectos anteriores a este cambio que se quedaron sin líder no se bloquean."""
        self.proyecto.proyectomiembro_set.update(es_lider=False)
        self.assertTrue(es_lider(self.analista, self.proyecto))
        self.assertTrue(es_lider(self.analista2, self.proyecto))
        self.assertFalse(es_lider(self.revisor, self.proyecto))

    # --- Analistas por módulo ---

    def test_analista_sin_modulos_trabaja_en_todo(self):
        self.organizado()
        self.assertTrue(puede_editar_requisito(self.analista2, self.r('RF-001')))

    def test_analista_solo_modifica_los_requisitos_de_sus_modulos(self):
        self.organizado()
        self.asignar(self.otro)
        self.miembro2.refresh_from_db()
        self.assertEqual(self.miembro2.descripcion_alcance(), 'Otro')
        texto_antes = self.r('RF-001').enunciado_final

        detalle = self.client.get(reverse('requisitos:detalle', args=[self.proyecto.pk, 'RF-001']))
        self.assertFalse(detalle.context['editable'])
        self.assertContains(detalle, f'RF-001 es del módulo {self.modulo_rf1}, a cargo de')
        self.client.post(self.url('RF-001'), {'accion': 'editar', 'texto': 'El sistema deberá hacer otra cosa.'})
        self.assertEqual(self.r('RF-001').enunciado_final, texto_antes)
        self.client.post(reverse('revision:enviar', args=[self.proyecto.pk, 'RF-001']))
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.BORRADOR)

        # Con el módulo a su cargo, sí
        self.asignar(self.modulo_rf1)
        self.assertTrue(puede_editar_requisito(self.analista2, self.r('RF-001')))
        self.client.post(reverse('revision:enviar', args=[self.proyecto.pk, 'RF-001']))
        self.assertEqual(self.r('RF-001').estado, EstadoFlujo.EN_REVISION)

    def test_enviar_listos_solo_envia_los_de_sus_modulos(self):
        self.organizado()
        self.asignar(self.modulo_rf1)
        self.enviar_todos()
        en_revision = set(Requisito.objects.filter(estado=EstadoFlujo.EN_REVISION).values_list('modulo', flat=True))
        self.assertEqual(en_revision, {self.modulo_rf1.pk})

    def test_requisito_sin_modulo_lo_puede_trabajar_cualquiera(self):
        self.organizado()
        self.asignar(self.otro)
        Requisito.objects.filter(codigo='RF-002').update(modulo=None)
        self.assertTrue(puede_editar_requisito(self.analista2, self.r('RF-002')))

    def test_el_lider_trabaja_en_todos_los_modulos(self):
        self.organizado()
        self.asignar(self.otro)
        self.assertTrue(puede_editar_requisito(self.analista, self.r('RF-001')))

    def test_filtro_solo_mis_modulos(self):
        self.organizado()
        self.asignar(self.modulo_rf1)
        lista = self.client.get(reverse('requisitos:lista', args=[self.proyecto.pk]), {'mios': '1'})
        modulos = {r.modulo_id for r in lista.context['requisitos']}
        self.assertEqual(modulos, {self.modulo_rf1.pk})
        self.assertContains(lista, 'Solo mis módulos')

    def test_ventana_agregar_primero_elige_el_rol(self):
        self.organizado()
        self.client.force_login(self.analista)
        detalle = self.client.get(reverse('proyectos:detalle', args=[self.proyecto.pk])).content.decode()
        self.assertIn('1. ¿Qué vas a agregar?', detalle)
        self.assertIn('2. Elige al analista y sus módulos', detalle)
        self.assertIn('2. Elige al revisor y su función', detalle)

    def test_el_rol_elegido_debe_coincidir_con_el_de_la_persona(self):
        self.client.force_login(self.analista)
        revisora = crear_usuario('rosa', 'Revisor / Interesado', 'Rosa')
        self.client.post(reverse('proyectos:agregar_miembro', args=[self.proyecto.pk]),
                         {'rol': 'analista', 'usuario': revisora.pk})
        self.assertFalse(ProyectoMiembro.objects.filter(usuario=revisora).exists())
        self.client.post(reverse('proyectos:agregar_miembro', args=[self.proyecto.pk]),
                         {'rol': 'revisor', 'usuario': revisora.pk})
        self.assertEqual(ProyectoMiembro.objects.get(usuario=revisora).rol_en_proyecto, RolMiembro.REVISOR)

    def test_agregar_analista_con_modulos_y_ver_el_equipo(self):
        self.organizado()
        nueva = crear_usuario('ana', ANALISTA, 'Ana')
        self.client.force_login(self.analista)
        self.client.post(reverse('proyectos:agregar_miembro', args=[self.proyecto.pk]),
                         {'usuario': nueva.pk, 'modulos': [self.otro.pk]})
        miembro = ProyectoMiembro.objects.get(usuario=nueva)
        self.assertEqual(list(miembro.modulos.all()), [self.otro])
        detalle = self.client.get(reverse('proyectos:detalle', args=[self.proyecto.pk]))
        self.assertContains(detalle, 'Líder')
        self.assertContains(detalle, 'Asignar módulos')
