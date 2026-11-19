"""
Orquestador del pipeline: ejecuta las fases sobre las fuentes elegidas y
guarda cada resultado intermedio en la base de datos.

    Fase 1  FragmentoOrigen (enunciados y ruido) + Actor
    Fase 2  Requisito (tipo, ISO 25010, entidades) + RequisitoFragmento
    Fase 3  Defecto (según las reglas léxicas activas)
    Fase 4  SugerenciaEars por requisito; queda "en curso" hasta que el analista las valide
    Fase 5+ pendientes.

La lógica de lenguaje vive en apps/nlp; aquí solo se coordina y se persiste.
"""

import re
import time

from django.db import transaction
from django.utils import timezone

from apps.catalogos.models import FasePipeline, ReglaLexica, SubcaracteristicaCalidad
from apps.core.opciones import EstadoEjecucion
from apps.nlp import analizador, defectos, proveedores
from apps.requisitos import historial, normalizacion
from apps.requisitos.models import Defecto, FragmentoOrigen, Requisito, RequisitoFragmento, TipoRequisito

from .models import Actor, EjecucionFase, EjecucionPipeline

PREFIJOS = {TipoRequisito.FUNCIONAL: 'RF', TipoRequisito.NO_FUNCIONAL: 'RNF'}


class ErrorPipeline(Exception):
    pass


class _Cronometro:
    """Marca una EjecucionFase como en curso y, al salir, como completada con su duración."""

    def __init__(self, fase):
        self.fase = fase

    def __enter__(self):
        self.inicio = time.perf_counter()
        self.fase.estado = EstadoEjecucion.EN_CURSO
        self.fase.iniciado_en = timezone.now()
        return self

    def __exit__(self, tipo_error, *_):
        if tipo_error is None:
            self.fase.estado = EstadoEjecucion.COMPLETADA
            self.fase.duracion_ms = round((time.perf_counter() - self.inicio) * 1000)
            self.fase.finalizado_en = timezone.now()
            self.fase.save()


def _siguientes_codigos(proyecto):
    """Contadores por prefijo a partir de los códigos ya usados: {'RF': 3, 'RNF': 1}."""
    contadores = {p: 0 for p in PREFIJOS.values()}
    for codigo in proyecto.requisitos.values_list('codigo', flat=True):
        m = re.fullmatch(r'(RF|RNF)-(\d+)', codigo)
        if m:
            contadores[m.group(1)] = max(contadores[m.group(1)], int(m.group(2)))
    return contadores


def ejecutar(proyecto, usuario, fuentes, modelo_lenguaje, filtrar_ruido=True,
             segmentar_oraciones=True, detectar_actores=True):
    """
    Ejecuta las fases 1-3. Devuelve la EjecucionPipeline creada. Si algo falla,
    se deshacen los datos parciales y se devuelve una ejecución 'fallida'.
    """
    proveedores.validar(modelo_lenguaje)  # sin clave de API: error claro antes de empezar
    fases = {f.numero: f for f in FasePipeline.objects.all()}
    if len(fases) < 6:
        raise ErrorPipeline('Faltan las fases en el catálogo. Ejecuta: python manage.py cargar_catalogos')
    opciones = {'filtrar_ruido': filtrar_ruido, 'segmentar_oraciones': segmentar_oraciones,
                'detectar_actores': detectar_actores}
    try:
        with transaction.atomic():
            return _ejecutar(proyecto, usuario, fuentes, modelo_lenguaje, fases, opciones)
    except Exception as error:  # se guarda el fallo para mostrarlo en pantalla
        ejecucion = EjecucionPipeline.objects.create(
            proyecto=proyecto, ejecutado_por=usuario, modelo_lenguaje=modelo_lenguaje,
            estado=EstadoEjecucion.FALLIDA, finalizado_en=timezone.now(), **opciones)
        ejecucion.fuentes.set(fuentes)
        EjecucionFase.objects.create(
            ejecucion_pipeline=ejecucion, fase_pipeline=fases[1], estado=EstadoEjecucion.FALLIDA,
            resumen_resultado=f'Error: {error}'[:255])
        return ejecucion


def _ejecutar(proyecto, usuario, fuentes, modelo_lenguaje, fases, opciones):
    ejecucion = EjecucionPipeline.objects.create(
        proyecto=proyecto, ejecutado_por=usuario, modelo_lenguaje=modelo_lenguaje,
        estado=EstadoEjecucion.EN_CURSO, **opciones)
    ejecucion.fuentes.set(fuentes)
    registros = {n: EjecucionFase.objects.create(ejecucion_pipeline=ejecucion, fase_pipeline=f)
                 for n, f in fases.items()}

    # --- Fase 1: segmentación, ruido y entidades ---
    candidatos = []  # (fragmento, enunciado)
    with _Cronometro(registros[1]):
        ruido = 0
        for fuente in fuentes:
            for e in analizador.analizar(fuente.contenido, **opciones):
                fragmento = FragmentoOrigen.objects.create(
                    fuente_texto=fuente, ejecucion_pipeline=ejecucion, texto=e.texto,
                    posicion_inicio=e.inicio, posicion_fin=e.fin, es_ruido=e.es_ruido)
                if e.es_ruido:
                    ruido += 1
                else:
                    candidatos.append((fragmento, e))
        registros[1].resumen_resultado = (
            f'{len(candidatos)} enunciados candidatos · {ruido} descartados como ruido')

    # --- Fase 2: clasificación ISO/IEC 25010 y creación de requisitos ---
    requisitos = []  # (requisito, enunciado)
    with _Cronometro(registros[2]):
        contadores = _siguientes_codigos(proyecto)
        subcaracteristicas = {
            (s.caracteristica_calidad.nombre, s.nombre): s
            for s in SubcaracteristicaCalidad.objects.select_related('caracteristica_calidad')}
        taxonomia = {}
        for caracteristica, sub in subcaracteristicas:
            taxonomia.setdefault(caracteristica, []).append(sub)
        # Claude clasifica todos los enunciados en una sola llamada; el simulado, uno por uno
        clasificaciones = proveedores.clasificar([e.texto for _, e in candidatos], modelo_lenguaje, taxonomia)
        for (fragmento, e), clasificacion in zip(candidatos, clasificaciones):
            prefijo = PREFIJOS[clasificacion.tipo]
            contadores[prefijo] += 1
            actor = None
            if e.actor:
                actor, _ = Actor.objects.get_or_create(proyecto=proyecto, nombre=e.actor)
            requisito = Requisito.objects.create(
                proyecto=proyecto, codigo=f'{prefijo}-{contadores[prefijo]:03d}',
                tipo=clasificacion.tipo, actor=actor,
                subcaracteristica_calidad=subcaracteristicas.get(
                    (clasificacion.caracteristica, clasificacion.subcaracteristica)),
                accion=e.accion[:80], objeto=e.objeto[:120], condicion=e.condicion[:200])
            RequisitoFragmento.objects.create(requisito=requisito, fragmento_origen=fragmento)
            requisitos.append((requisito, e))
        funcionales = sum(1 for r, _ in requisitos if r.tipo == TipoRequisito.FUNCIONAL)
        registros[2].resumen_resultado = (
            f'{funcionales} funcionales · {len(requisitos) - funcionales} no funcionales')

    # --- Fase 3: defectos según las reglas léxicas activas ---
    with _Cronometro(registros[3]):
        reglas_bd = {r.codigo: r for r in ReglaLexica.objects.filter(activa=True).select_related('tipo_defecto')}
        reglas = [defectos.Regla(r.codigo, r.tipo_defecto.nombre, r.patron, r.accion_sugerida)
                  for r in reglas_bd.values()]
        total, afectados = 0, 0
        for requisito, e in requisitos:
            hallazgos = defectos.detectar(e.texto, e.verbos_coordinados, reglas)
            for h in hallazgos:
                regla = reglas_bd[h.regla.codigo]
                Defecto.objects.create(
                    requisito=requisito, tipo_defecto=regla.tipo_defecto, regla_lexica=regla,
                    termino=h.termino[:150], detalle=h.detalle, severidad=h.severidad)
            total += len(hallazgos)
            afectados += bool(hallazgos)
        registros[3].resumen_resultado = f'{total} defectos en {afectados} requisitos'

    # --- Fase 4: sugerencias EARS (la fase queda en curso hasta que el analista las valide) ---
    inicio = time.perf_counter()
    registros[4].iniciado_en = timezone.now()
    normalizacion.generar_sugerencias([r for r, _ in requisitos], modelo_lenguaje)
    for requisito, _ in requisitos:  # primera versión del historial: tal como salió del texto
        historial.capturar(requisito, usuario, 'extraer_requisito',
                           f'Extraído del texto por el pipeline ({modelo_lenguaje})')
    registros[4].estado = EstadoEjecucion.EN_CURSO
    registros[4].duracion_ms = round((time.perf_counter() - inicio) * 1000)
    registros[4].resumen_resultado = f'0 de {len(requisitos)} validados por el analista'
    registros[4].save()
    if not requisitos:  # nada que validar
        normalizacion.actualizar_fase4(proyecto)

    # Las fases 5 y 6 quedan pendientes
    return ejecucion


def puede_reprocesar(proyecto):
    """Solo si ningún requisito avanzó más allá de borrador (no se pierde trabajo validado)."""
    return not proyecto.requisitos.exclude(estado='borrador').exists()


@transaction.atomic
def limpiar_resultados(proyecto):
    """Borra requisitos, fragmentos y ejecuciones del proyecto (las fuentes se conservan)."""
    proyecto.requisitos.all().delete()
    proyecto.ejecuciones.all().delete()  # en cascada: fases, fragmentos y vínculos con fuentes
