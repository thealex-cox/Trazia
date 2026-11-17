"""
Crea un proyecto de demostración completo recorriendo el flujo real de la
plataforma (los mismos servicios que usan las pantallas):

  ingesta -> pipeline (fases 1-4) -> validación EARS -> fase 5 -> revisión -> SRS v1.0

Uso:
    python manage.py cargar_demo              # lo crea si no existe
    python manage.py cargar_demo --reiniciar  # lo borra y lo vuelve a crear
"""

import re
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.catalogos.models import FuncionRevision, ModeloLenguaje, PatronEars, PlantillaSrs, TipoFuente
from apps.core.actividad import registrar
from apps.documentos import versiones
from apps.proyectos import pipeline
from apps.proyectos.forms import ProyectoForm
from apps.proyectos.models import (Actor, Cliente, FuenteTexto, MedioCarga, Proyecto, ProyectoMiembro, RolMiembro,
                                   TerminoGlosario)
from apps.proyectos.texto import limpiar
from apps.requisitos import normalizacion, organizacion
from apps.revision import flujo

NOMBRE = 'Sistema de citas médicas (demo)'
CLIENTE = 'Clínica San Rafael'
DESCRIPCION = 'Agendamiento de citas en línea, agenda médica, notificaciones y reportes para una clínica.'

FUENTES = [
    ('minuta_reunion_28-09.txt', 'Minuta de reunión', '2026-09-28',
     "Reunión con la Dra. León – 28/09/2026.\n"
     "Bueno, la idea es que los pacientes puedan sacar su cita desde el celular sin tener que llamar. "
     "Que el sistema sea rápido, que no se demore mucho al cargar los horarios. "
     "Cuando el paciente agende, le debería llegar un correo con la confirmación. "
     "El médico tiene que poder ver su agenda del día y las citas de la semana. "
     "Si un paciente no llega a la cita, la recepcionista la marca como inasistencia. "
     "(Interrupción: café, se retoma a los 5 minutos.) "
     "Los datos de los pacientes son delicados, tienen que estar protegidos adecuadamente. "
     "También sería bueno que se puedan ver reportes de citas por especialidad, etc."),
    ('entrevista_recepcion.txt', 'Transcripción de entrevista', '2026-09-30',
     "Entrevista con la recepcionista – 30/09/2026.\n"
     "Nosotras también agendamos a los que llaman por teléfono, así que el sistema debe permitir que la "
     "recepcionista registre citas con la cédula del paciente. "
     "Muchos pacientes llaman para cambiar la hora de la cita, entonces el paciente debería poder reprogramar "
     "su cita hasta 24 horas antes. "
     "Cuando se cancele una cita, el sistema tiene que liberar el horario para otro paciente. "
     "(Suena el teléfono.) "
     "El administrador necesita gestionar los médicos y sus horarios de atención. "
     "Sería ideal que el sistema envíe un recordatorio por SMS un día antes de la cita."),
]

# Lo que el ANALISTA decide en cada requisito (se identifica por un trozo del texto de origen).
# Sin entrada = acepta la sugerencia tal cual.
#   texto: enunciado final editado · patron · atributos corregidos · criterio con valores concretos
DECISIONES = {
    'sacar su cita': {
        'texto': 'El sistema deberá permitir al paciente registrar una cita médica seleccionando especialidad, '
                 'médico, fecha y horario disponible.'},
    'sea rápido': {
        'texto': 'Cuando el paciente solicite los horarios de un médico, el sistema deberá mostrarlos en un tiempo '
                 'máximo de 2 segundos para el 95 % de las solicitudes.',
        'patron': 'Dirigido por evento',
        'criterio': ('existen 50 usuarios concurrentes', 'un paciente consulta los horarios de un médico',
                     'la respuesta se muestra en 2 segundos o menos en el 95 % de las consultas')},
    'llegar un correo': {
        'texto': 'Cuando el paciente registre una cita, el sistema deberá enviar un correo electrónico de confirmación.'},
    'no llega a la cita': {
        'texto': 'Si un paciente no se presenta a la cita, entonces el sistema deberá permitir a la recepcionista '
                 'marcar la cita como inasistencia.',
        'atributos': {'accion': 'marcar', 'objeto': 'cita como inasistencia', 'actor': 'Recepcionista'}},
    'son delicados': {
        'texto': 'El sistema deberá cifrar los datos personales de los pacientes y restringir su acceso a los '
                 'usuarios autenticados según su rol.',
        'criterio': ('un usuario con rol Recepcionista ha iniciado sesión',
                     'intenta abrir el historial clínico de un paciente',
                     'el sistema deniega el acceso y registra el intento en la bitácora')},
    'agendamos a los que llaman': {
        'texto': 'El sistema deberá permitir a la recepcionista registrar citas para pacientes que llaman por '
                 'teléfono, identificándolos por su cédula.',
        'atributos': {'accion': 'registrar', 'objeto': 'cita', 'actor': 'Recepcionista'}},
    'reprogramar': {
        'texto': 'El sistema deberá permitir al paciente reprogramar su cita hasta 24 horas antes de la hora agendada.'},
    'recordatorio por SMS': {
        'texto': 'El sistema deberá enviar un recordatorio por SMS al paciente 24 horas antes de su cita.'},
}

# Revisores del proyecto demo: (usuario, función de revisión)
EQUIPO_REVISION = [('revisor', 'Negocio'), ('revisor_tecnico', 'Técnica'), ('revisor_qa', 'Calidad (QA)')]

# Lo que hace la revisora de Calidad (el resto se aprueba). El último valor son los puntos
# de su lista de verificación que no se cumplen (3 = «No le falta información (completo)»).
OBSERVAR = ('llegar un correo', 'incompletitud',
            'Indica qué datos debe incluir el correo (fecha, hora, médico y consultorio) y en cuánto tiempo debe llegar.',
            [3])
DEJAR_EN_REVISION = 'recordatorio por SMS'

GLOSARIO = [
    ('Cita médica', 'Reserva de un horario de atención con un médico de una especialidad.'),
    ('Inasistencia', 'Estado de una cita cuyo paciente no se presentó a la hora agendada.'),
    ('Agenda', 'Conjunto de citas asignadas a un médico en un período.'),
    ('Especialidad', 'Área médica a la que pertenece un médico (p. ej. Cardiología).'),
]


class Command(BaseCommand):
    help = 'Crea un proyecto de demostración recorriendo el flujo completo (pipeline, revisión y SRS).'

    def add_arguments(self, parser):
        parser.add_argument('--reiniciar', action='store_true', help='Borra el proyecto demo y lo vuelve a crear.')

    def handle(self, *args, **opciones):
        call_command('cargar_catalogos', stdout=StringIO())
        call_command('crear_usuarios_demo', stdout=StringIO())

        existente = Proyecto.objects.filter(nombre=NOMBRE).first()
        if existente and not opciones['reiniciar']:
            self.stdout.write(self.style.WARNING(
                f'El proyecto demo ya existe ({existente.codigo}). Usa --reiniciar para volver a crearlo.'))
            return
        if existente:
            self._borrar(existente)
            self.stdout.write(f'Proyecto demo anterior ({existente.codigo}) eliminado.')

        proyecto = self._crear()
        self.stdout.write(self.style.SUCCESS(f'Proyecto demo creado: {proyecto.codigo} – {proyecto.nombre}'))
        estados = {}
        for estado in proyecto.requisitos.values_list('estado', flat=True):
            estados[estado] = estados.get(estado, 0) + 1
        self.stdout.write(f'  Requisitos por estado: {estados}')
        self.stdout.write(f'  SRS: versión {proyecto.versiones_srs.first().numero_version} (borrador)')
        self.stdout.write('  Entra como analista / Analista2026!  o  revisor / Revisor2026!')
        self.stdout.write('  Revisores por función: revisor (Negocio), revisor_tecnico (Técnica), '
                          'revisor_qa (Calidad) · clave Revisor2026!')

    # --- Pasos ---

    @staticmethod
    def _borrar(proyecto):
        for version in proyecto.versiones_srs.all():
            for exportacion in version.exportaciones.all():
                exportacion.archivo.delete(save=False)
        for fuente in proyecto.fuentes.all():
            if fuente.archivo:
                fuente.archivo.delete(save=False)
        proyecto.requisitos.all().delete()  # antes que los actores (protegidos) para no bloquear la cascada
        proyecto.delete()

    @transaction.atomic
    def _crear(self):
        usuarios = get_user_model().objects
        analista = usuarios.get(username='analista')
        hoy = timezone.localdate()

        # 1. Proyecto y equipo
        proyecto = Proyecto.objects.create(
            codigo=ProyectoForm.siguiente_codigo(), nombre=NOMBRE, descripcion=DESCRIPCION,
            fecha_inicio=hoy - timedelta(days=30), fecha_fin_estimada=hoy + timedelta(days=30),
            cliente=Cliente.objects.get_or_create(nombre=CLIENTE)[0], creado_por=analista)
        ProyectoMiembro.objects.create(proyecto=proyecto, usuario=analista, rol_en_proyecto=RolMiembro.ANALISTA,
                                       es_lider=True)
        # Tres revisores, cada uno con su función
        revisores = {}
        for usuario, funcion in EQUIPO_REVISION:
            revisores[funcion] = usuarios.get(username=usuario)
            ProyectoMiembro.objects.create(proyecto=proyecto, usuario=revisores[funcion],
                                           rol_en_proyecto=RolMiembro.REVISOR,
                                           funcion_revision=FuncionRevision.objects.get(nombre=funcion))
        registrar(analista, proyecto, 'crear_proyecto', f'Creó el proyecto {proyecto.codigo}')

        # 2. Ingesta
        fuentes = []
        for nombre, tipo, fecha, contenido in FUENTES:
            texto = limpiar(contenido)
            fuentes.append(FuenteTexto.objects.create(
                proyecto=proyecto, tipo_fuente=TipoFuente.objects.get(nombre=tipo), medio_carga=MedioCarga.TEXTO,
                nombre_archivo=nombre, contenido=texto, fecha_fuente=fecha,
                tamano_bytes=len(texto.encode('utf-8')), cargado_por=analista))
            registrar(analista, proyecto, 'cargar_fuente', f'Cargó {nombre}')

        # 3. Pipeline (fases 1-4)
        modelo = ModeloLenguaje.objects.get(identificador_api='simulado')
        pipeline.ejecutar(proyecto, analista, fuentes, modelo)
        registrar(analista, proyecto, 'ejecutar_pipeline', f'Ejecutó el pipeline sobre {len(fuentes)} textos')

        # 4. El analista valida cada sugerencia EARS
        for requisito in proyecto.requisitos.all():
            decision = self._decision(requisito)
            if 'atributos' in decision:
                datos = decision['atributos']
                requisito.accion, requisito.objeto = datos['accion'], datos['objeto']
                requisito.actor = Actor.objects.get_or_create(proyecto=proyecto, nombre=datos['actor'])[0]
                requisito.save()
            patron = PatronEars.objects.filter(nombre=decision.get('patron', '')).first()
            if 'texto' in decision:
                normalizacion.guardar_edicion(requisito, analista, decision['texto'], patron)
            else:
                normalizacion.aceptar(requisito, analista, normalizacion.sugerencia_vigente(requisito))

        # 5. Organización modular y criterios con valores concretos
        organizacion.ejecutar_fase5(proyecto, analista)
        for requisito in proyecto.requisitos.all():
            criterio = self._decision(requisito).get('criterio')
            if criterio:
                requisito.criterios.update(dado=criterio[0], cuando=criterio[1], entonces=criterio[2])

        # 6. Revisión por funciones: se envía todo. Negocio y Técnica aprueban; Calidad observa uno,
        #    deja otro pendiente (queda en revisión con 2 de 3 funciones) y aprueba el resto.
        flujo.enviar(proyecto.requisitos.prefetch_related('criterios'), analista)
        for requisito in proyecto.requisitos.filter(estado='en_revision'):
            origen = self._origen(requisito)
            for funcion in ('Negocio', 'Técnica'):
                self._aprobar(requisito, revisores[funcion])
            if OBSERVAR[0] in origen:
                flujo.observar(requisito, revisores['Calidad (QA)'], OBSERVAR[1], OBSERVAR[2],
                               incumplidos=OBSERVAR[3])
            elif DEJAR_EN_REVISION not in origen:
                self._aprobar(requisito, revisores['Calidad (QA)'])

        # 7. Glosario y SRS v1.0 (borrador, porque no todo está aprobado)
        for termino, definicion in GLOSARIO:
            TerminoGlosario.objects.create(proyecto=proyecto, termino=termino, definicion=definicion)
        plantilla = PlantillaSrs.objects.filter(nombre__contains='Completa').first()
        versiones.generar(proyecto, analista, plantilla, versiones.secciones_por_defecto(plantilla), '1.0')
        return proyecto

    @staticmethod
    def _aprobar(requisito, revisor):
        """Aprueba con la función del revisor, confirmando toda su lista de verificación."""
        requisito.refresh_from_db()
        fila = flujo.fila_del_revisor(requisito, revisor)
        if fila:
            flujo.aprobar(requisito, revisor, verificados=range(len(fila['items'])))

    @staticmethod
    def _origen(requisito):
        return ' '.join(requisito.fragmentos.values_list('texto', flat=True))

    def _decision(self, requisito):
        origen = self._origen(requisito)
        return next((d for clave, d in DECISIONES.items() if re.search(re.escape(clave), origen)), {})
