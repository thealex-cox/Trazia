"""
Flujo de aprobación de requisitos (máquina de estados).

    borrador ──enviar──► en_revision ──aprueban todas las funciones──► aprobado
                              │
                              └─observa cualquiera──► observado ──(corregir, resolver, enviar)──► en_revision

Revisión por funciones: cada revisor del proyecto tiene una función
(Negocio, Técnica, Calidad, Seguridad... o General si no tiene). Un requisito
necesita la aprobación de cada función que le corresponde (según su alcance)
y que tenga al menos un revisor en el proyecto. Basta un revisor por función.

Cada envío abre una ronda nueva (Requisito.ronda_revision): las aprobaciones
de rondas anteriores no cuentan, porque el requisito pudo cambiar.

Cada transición deja rastro: DictamenRequisito (decisión del revisor, con su
lista de verificación), Observacion (comentario) y RegistroActividad (historial).
"""

from django.db import transaction
from django.utils import timezone

from apps.core.actividad import registrar
from apps.core.opciones import EstadoFlujo
from apps.nlp.ears import tiene_marcadores

from .models import DecisionDictamen, DictamenRequisito, EstadoObservacion, Observacion

ENVIABLES = (EstadoFlujo.BORRADOR, EstadoFlujo.OBSERVADO)


class TransicionInvalida(Exception):
    pass


def problemas_para_enviar(requisito):
    """Lista de lo que impide enviar el requisito a revisión (vacía si está listo)."""
    problemas = []
    if requisito.estado not in ENVIABLES:
        problemas.append(f'Está {requisito.get_estado_display().lower()}.')
        return problemas
    if not requisito.enunciado_final:
        problemas.append('Falta validar el enunciado EARS.')
    elif tiene_marcadores(requisito.enunciado_final):
        problemas.append('El enunciado tiene [marcadores] sin completar.')
    criterios = list(requisito.criterios.all())
    if not criterios:
        problemas.append('Necesita al menos un criterio de aceptación.')
    elif any(tiene_marcadores(f'{c.dado} {c.cuando} {c.entonces}') for c in criterios):
        problemas.append('Un criterio de aceptación tiene [marcadores] sin completar.')
    if requisito.modulo_id is None:
        problemas.append('Falta asignar el módulo.')
    if not requisito.prioridad:
        problemas.append('Falta la prioridad MoSCoW.')
    if requisito.observaciones.filter(estado=EstadoObservacion.ABIERTA).exists():
        problemas.append('Tiene observaciones abiertas: resuélvelas antes de reenviar.')
    return problemas


def actualizar_estado_proyecto(proyecto):
    """El estado del proyecto se deriva del de sus requisitos."""
    estados = set(proyecto.requisitos.values_list('estado', flat=True))
    if not estados:
        nuevo = EstadoFlujo.BORRADOR
    elif estados == {EstadoFlujo.APROBADO}:
        nuevo = EstadoFlujo.APROBADO
    elif EstadoFlujo.OBSERVADO in estados:
        nuevo = EstadoFlujo.OBSERVADO
    elif EstadoFlujo.EN_REVISION in estados:
        nuevo = EstadoFlujo.EN_REVISION
    else:
        nuevo = EstadoFlujo.BORRADOR
    if proyecto.estado != nuevo:
        proyecto.estado = nuevo
        proyecto.save(update_fields=['estado', 'actualizado_en'])


def _cambiar_estado(requisito, estado):
    requisito.estado = estado
    requisito.save(update_fields=['estado', 'actualizado_en'])


# --- Analista ---

@transaction.atomic
def enviar(requisitos, usuario):
    """
    Envía a revisión los requisitos que estén listos. Devuelve
    (enviados, omitidos) donde omitidos es {codigo: [problemas]}.
    """
    enviados, omitidos, proyectos = [], {}, set()
    for requisito in requisitos:
        problemas = problemas_para_enviar(requisito)
        if problemas:
            omitidos[requisito.codigo] = problemas
            continue
        reenvio = requisito.estado == EstadoFlujo.OBSERVADO
        requisito.ronda_revision += 1
        requisito.estado = EstadoFlujo.EN_REVISION
        requisito.save(update_fields=['estado', 'ronda_revision', 'actualizado_en'])
        registrar(usuario, requisito.proyecto, 'enviar_revision',
                  f'{"Reenvió" if reenvio else "Envió"} {requisito.codigo} a revisión', requisito)
        enviados.append(requisito)
        proyectos.add(requisito.proyecto)
    for proyecto in proyectos:
        actualizar_estado_proyecto(proyecto)
    if enviados:
        from . import notificaciones
        notificaciones.enviados_a_revision(enviados, usuario)
    return enviados, omitidos


@transaction.atomic
def resolver_observacion(observacion, usuario):
    if observacion.estado == EstadoObservacion.RESUELTA:
        return
    observacion.estado = EstadoObservacion.RESUELTA
    observacion.resuelta_por = usuario
    observacion.resuelta_en = timezone.now()
    observacion.save(update_fields=['estado', 'resuelta_por', 'resuelta_en'])
    requisito = observacion.requisito
    registrar(usuario, requisito.proyecto, 'resolver_observacion',
              f'Resolvió una observación de {requisito.codigo}', requisito)


# --- Revisor ---

def revisores_del_proyecto(proyecto):
    """Miembros con rol de revisor, con su función (una consulta; se puede reutilizar entre requisitos)."""
    from apps.proyectos.models import ProyectoMiembro, RolMiembro  # import local: evita ciclo entre apps
    return list(ProyectoMiembro.objects.filter(proyecto=proyecto, rol_en_proyecto=RolMiembro.REVISOR)
                .select_related('usuario', 'funcion_revision')
                .prefetch_related('funcion_revision__caracteristicas'))


def estado_revision(requisito, miembros=None):
    """
    Una fila por función que debe revisar el requisito, en orden:
        {'funcion', 'nombre', 'icono', 'items', 'revisores', 'dictamen', 'aprobada'}
    `dictamen` es la última decisión de esa función en la ronda actual (o None).

    Si ninguna función del equipo cubre el requisito (p. ej. solo hay revisor
    de Seguridad y el requisito es funcional), cualquier revisor puede
    aprobarlo: así nunca queda un requisito sin quién lo revise.
    """
    miembros = revisores_del_proyecto(requisito.proyecto) if miembros is None else miembros
    filas = {}
    for m in miembros:
        funcion = m.funcion_revision
        if funcion is None or funcion.aplica_a(requisito):
            fila = filas.setdefault(m.funcion_revision_id, {'funcion': funcion, 'revisores': []})
            fila['revisores'].append(m.usuario)
    cualquiera = not filas and bool(miembros)
    if cualquiera:
        filas = {'todos': {'funcion': None, 'revisores': [m.usuario for m in miembros]}}

    dictamenes = list(requisito.dictamenes.filter(ronda=requisito.ronda_revision).order_by('-creado_en', '-pk'))
    resultado = []
    for fila in filas.values():
        funcion = fila['funcion']
        ids = {u.pk for u in fila['revisores']}
        fila['dictamen'] = next((d for d in dictamenes if d.revisor_id in ids and (
            cualquiera or d.funcion_revision_id == (funcion.pk if funcion else None))), None)
        fila['aprobada'] = bool(fila['dictamen'] and fila['dictamen'].decision == DecisionDictamen.APROBADO)
        fila['nombre'] = funcion.nombre if funcion else ('Cualquier revisor' if cualquiera else 'General')
        fila['icono'] = funcion.icono if funcion and funcion.icono else 'bi-person-check'
        fila['items'] = funcion.items() if funcion else []
        resultado.append(fila)
    # Primero las funciones del catálogo (por su orden); el revisor general al final
    resultado.sort(key=lambda f: (f['funcion'] is None, f['funcion'].orden if f['funcion'] else 0, f['nombre']))
    return resultado


def fila_del_revisor(requisito, usuario, miembros=None):
    """La fila que le toca dictaminar a `usuario` en este requisito, o None si no le toca."""
    if requisito.estado != EstadoFlujo.EN_REVISION:
        return None
    for fila in estado_revision(requisito, miembros):
        if not fila['dictamen'] and any(u.pk == usuario.pk for u in fila['revisores']):
            return fila
    return None


def marcar_enviado_en(requisitos):
    """
    Agrega a cada requisito `enviado_en` (último envío a revisión, según la bitácora) y `dias_espera`.
    Sin registro en la bitácora (datos antiguos) se usa la última edición.
    """
    from django.db.models import Max
    from django.utils import timezone

    from apps.core.models import RegistroActividad
    fechas = dict(RegistroActividad.objects.filter(accion='enviar_revision', requisito__in=requisitos)
                  .values('requisito_id').annotate(ultima=Max('creado_en')).values_list('requisito_id', 'ultima'))
    ahora = timezone.now()
    for r in requisitos:
        r.enviado_en = fechas.get(r.pk) or r.actualizado_en
        r.dias_espera = (ahora - r.enviado_en).days
    return requisitos


def pendientes_de(usuario, requisitos):
    """De los requisitos dados (en revisión), los que esperan el dictamen de `usuario`."""
    cache = {}
    resultado = []
    for requisito in requisitos:
        if requisito.proyecto_id not in cache:
            cache[requisito.proyecto_id] = revisores_del_proyecto(requisito.proyecto)
        if fila_del_revisor(requisito, usuario, cache[requisito.proyecto_id]):
            resultado.append(requisito)
    return resultado


def _miembro(requisito, revisor):
    from apps.proyectos.models import RolMiembro
    miembro = requisito.proyecto.proyectomiembro_set.filter(
        usuario=revisor, rol_en_proyecto=RolMiembro.REVISOR).select_related('funcion_revision').first()
    if miembro is None:
        raise TransicionInvalida('No eres revisor de este proyecto.')
    return miembro


def _exigir_turno(requisito, revisor):
    """Comprueba que el requisito está en revisión y que a este revisor le toca dictaminar."""
    if requisito.estado != EstadoFlujo.EN_REVISION:
        raise TransicionInvalida(f'{requisito.codigo} no está en revisión.')
    miembro = _miembro(requisito, revisor)
    fila = fila_del_revisor(requisito, revisor)
    if fila is None:
        raise TransicionInvalida(f'Tu función ({miembro.nombre_funcion}) ya dictaminó {requisito.codigo} '
                                 f'en esta ronda o no le corresponde revisarlo.')
    return miembro, fila


def _indices(valores, items):
    """Convierte los índices enviados por el formulario ('0', '2'...) en posiciones válidas."""
    return {int(v) for v in valores or [] if str(v).isdigit() and int(v) < len(items)}


def completar_si_aprobado(requisito, usuario):
    """Si todas las funciones ya aprobaron, el requisito pasa a aprobado. Devuelve True si cambió."""
    if requisito.estado != EstadoFlujo.EN_REVISION:
        return False
    filas = estado_revision(requisito)
    if not filas or not all(f['aprobada'] for f in filas):
        return False
    _cambiar_estado(requisito, EstadoFlujo.APROBADO)
    if len(filas) > 1:
        registrar(usuario, requisito.proyecto, 'aprobar_requisito',
                  f'{requisito.codigo} quedó aprobado por todas las funciones', requisito)
    else:
        from apps.requisitos import historial
        historial.capturar(requisito, usuario, 'aprobar_requisito', f'{requisito.codigo} quedó aprobado')
    actualizar_estado_proyecto(requisito.proyecto)
    from . import notificaciones
    notificaciones.aprobado(requisito, usuario)
    return True


@transaction.atomic
def aprobar(requisito, revisor, comentario='', verificados=None):
    """
    Aprobación de la función del revisor. `verificados` son los índices de la
    lista de verificación que confirmó: para aprobar hay que confirmarlos todos.
    Devuelve True si con esta aprobación el requisito quedó aprobado.
    """
    miembro, fila = _exigir_turno(requisito, revisor)
    items = fila['items'] if fila['funcion'] else []
    confirmados = _indices(verificados, items)
    if len(confirmados) < len(items):
        raise TransicionInvalida(f'Para aprobar {requisito.codigo} confirma todos los puntos de la lista '
                                 f'de verificación de {fila["nombre"]}.')
    DictamenRequisito.objects.create(
        requisito=requisito, revisor=revisor, funcion_revision=miembro.funcion_revision,
        ronda=requisito.ronda_revision, decision=DecisionDictamen.APROBADO,
        verificacion=[{'punto': item, 'cumple': True} for item in items])
    if comentario.strip():
        Observacion.objects.create(requisito=requisito, autor=revisor, funcion_revision=miembro.funcion_revision,
                                   categoria='otro', texto=comentario.strip(), estado=EstadoObservacion.RESUELTA,
                                   resuelta_por=revisor, resuelta_en=timezone.now())
    registrar(revisor, requisito.proyecto, 'aprobar_requisito',
              f'Aprobó {requisito.codigo} ({miembro.nombre_funcion})', requisito)
    return completar_si_aprobado(requisito, revisor)


@transaction.atomic
def observar(requisito, revisor, categoria, texto, solicitar_cambio=False, incumplidos=None):
    """
    Cualquier función puede observar: el requisito vuelve al analista y, al
    reenviarlo, empieza una ronda nueva. `incumplidos` son los índices de los
    puntos de la lista de verificación que no se cumplen.
    """
    miembro, fila = _exigir_turno(requisito, revisor)
    items = fila['items'] if fila['funcion'] else []
    decision = DecisionDictamen.CAMBIO_SOLICITADO if solicitar_cambio else DecisionDictamen.OBSERVADO
    DictamenRequisito.objects.create(
        requisito=requisito, revisor=revisor, funcion_revision=miembro.funcion_revision,
        ronda=requisito.ronda_revision, decision=decision,
        verificacion=[{'punto': items[i], 'cumple': False} for i in sorted(_indices(incumplidos, items))])
    observacion = Observacion.objects.create(requisito=requisito, autor=revisor,
                                             funcion_revision=miembro.funcion_revision,
                                             categoria=categoria, texto=texto.strip())
    _cambiar_estado(requisito, EstadoFlujo.OBSERVADO)
    accion = 'Solicitó un cambio en' if solicitar_cambio else 'Observó'
    registrar(revisor, requisito.proyecto, 'observar_requisito',
              f'{accion} {requisito.codigo} ({miembro.nombre_funcion})', requisito)
    actualizar_estado_proyecto(requisito.proyecto)
    from . import notificaciones
    notificaciones.observado(requisito, revisor, observacion)
    return observacion


def reevaluar_proyecto(proyecto, usuario):
    """
    Tras quitar a un revisor puede que ya no falte ninguna función en algunos
    requisitos: esos se aprueban. Devuelve cuántos cambiaron.
    """
    return sum(completar_si_aprobado(r, usuario)
               for r in proyecto.requisitos.filter(estado=EstadoFlujo.EN_REVISION))
