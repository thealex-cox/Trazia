"""
Herramientas de solo lectura que Claude puede usar para consultar los proyectos.

Cada herramienta recibe el usuario y solo ve los proyectos de proyectos_visibles(usuario): un revisor no puede
leer, por medio del asistente, un proyecto al que no está asignado. Ninguna herramienta modifica datos.

Las respuestas son JSON compacto con enlaces (url) a las páginas, para que el asistente los ofrezca al usuario.
"""

import json

from django.db.models import Count, Q
from django.urls import reverse

from apps.core.busqueda import patron
from apps.core.models import RegistroActividad
from apps.core.opciones import EstadoFlujo
from apps.proyectos.permisos import proyectos_visibles
from apps.proyectos.servicios import con_resumen
from apps.requisitos.models import Prioridad, Requisito, TipoRequisito
from apps.revision.models import EstadoObservacion, Observacion

LIMITE_REQUISITOS = 40

DEFINICIONES = [
    {
        'name': 'listar_proyectos',
        'description': 'Lista los proyectos que el usuario puede ver, con su código, cliente, estado, equipo y '
                       'cuántos requisitos tiene y cuántos están aprobados. Úsala para ubicar un proyecto o '
                       'responder preguntas generales sobre todos los proyectos.',
        'input_schema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    {
        'name': 'resumen_proyecto',
        'description': 'Resumen de un proyecto: requisitos por estado, tipo y prioridad, defectos sin resolver, '
                       'observaciones abiertas del revisor, versiones del SRS y avance del pipeline.',
        'input_schema': {
            'type': 'object',
            'properties': {'proyecto': {'type': 'string', 'description': 'Código (p. ej. PRY-001) o nombre.'}},
            'required': ['proyecto'],
            'additionalProperties': False,
        },
    },
    {
        'name': 'buscar_requisitos',
        'description': f'Busca requisitos con filtros y devuelve como máximo {LIMITE_REQUISITOS}, con su '
                       'enunciado, estado, prioridad y módulo. Sin proyecto busca en todos los visibles. '
                       'Todos los filtros son opcionales y se combinan.',
        'input_schema': {
            'type': 'object',
            'properties': {
                'proyecto': {'type': 'string', 'description': 'Código o nombre del proyecto.'},
                'estado': {'type': 'string', 'enum': [v for v, _ in EstadoFlujo.choices]},
                'tipo': {'type': 'string', 'enum': [v for v, _ in TipoRequisito.choices]},
                'prioridad': {'type': 'string', 'enum': [v for v, _ in Prioridad.choices] + ['sin_prioridad']},
                'texto': {'type': 'string', 'description': 'Palabra o frase a buscar en el código, el enunciado, '
                                                           'el módulo o el texto de origen.'},
                'con_defectos_abiertos': {'type': 'boolean'},
                'con_observaciones_abiertas': {'type': 'boolean'},
                'sin_validar': {'type': 'boolean', 'description': 'Solo los que aún no tienen enunciado validado.'},
            },
            'additionalProperties': False,
        },
    },
    {
        'name': 'ver_requisito',
        'description': 'Detalle completo de un requisito: enunciado, atributos, defectos, criterios '
                       'Given-When-Then, observaciones del revisor y texto de origen.',
        'input_schema': {
            'type': 'object',
            'properties': {
                'proyecto': {'type': 'string', 'description': 'Código o nombre del proyecto.'},
                'codigo': {'type': 'string', 'description': 'Código del requisito, p. ej. RF-003.'},
            },
            'required': ['proyecto', 'codigo'],
            'additionalProperties': False,
        },
    },
    {
        'name': 'actividad_reciente',
        'description': 'Últimas acciones registradas (quién envió, aprobó, observó, generó el SRS, etc.).',
        'input_schema': {
            'type': 'object',
            'properties': {
                'proyecto': {'type': 'string', 'description': 'Código o nombre; vacío para todos los proyectos.'},
                'limite': {'type': 'integer', 'minimum': 1, 'maximum': 30},
            },
            'additionalProperties': False,
        },
    },
]

# Nombre que se muestra bajo la respuesta ("Consultó: requisitos del proyecto")
ETIQUETAS = {
    'listar_proyectos': 'tus proyectos',
    'resumen_proyecto': 'resumen del proyecto',
    'buscar_requisitos': 'requisitos',
    'ver_requisito': 'detalle de un requisito',
    'actividad_reciente': 'actividad reciente',
}


class NoEncontrado(Exception):
    pass


def _proyecto(usuario, referencia):
    referencia = (referencia or '').strip()
    if not referencia:
        raise NoEncontrado('Indica el código o el nombre del proyecto.')
    visibles = proyectos_visibles(usuario)
    proyecto = (visibles.filter(codigo__iexact=referencia).first()
                or visibles.filter(nombre__iregex=patron(referencia)).first())
    if proyecto is None:
        raise NoEncontrado(f'No hay un proyecto «{referencia}» entre los que este usuario puede ver.')
    return proyecto


def _req_breve(r):
    return {
        'codigo': r.codigo, 'proyecto': r.proyecto.codigo,
        'enunciado': r.enunciado_final or '(sin validar)',
        'estado': r.get_estado_display(), 'tipo': r.get_tipo_display(),
        'prioridad': r.get_prioridad_display() or None,
        'modulo': r.modulo.nombre if r.modulo else None,
        'url': reverse('requisitos:detalle', args=[r.proyecto_id, r.codigo]),
    }


def listar_proyectos(usuario):
    proyectos = con_resumen(proyectos_visibles(usuario).order_by('codigo'))
    return {'proyectos': [{
        'codigo': p.codigo, 'nombre': p.nombre, 'cliente': p.cliente.nombre, 'estado': p.get_estado_display(),
        'situacion': p.get_situacion_display(), 'fecha_inicio': f'{p.fecha_inicio:%d/%m/%Y}',
        'fecha_fin_estimada': f'{p.fecha_fin_estimada:%d/%m/%Y}' if p.fecha_fin_estimada else None,
        'fecha_cierre': f'{p.fecha_cierre:%d/%m/%Y}' if p.fecha_cierre else None,
        'requisitos': p.total_requisitos, 'aprobados': p.aprobados, 'fases_completadas': f'{p.fase} de 6',
        'analistas': [u.get_full_name() or u.username for u in p.analistas],
        'revisores': [u.get_full_name() or u.username for u in p.revisores],
        'url': reverse('proyectos:detalle', args=[p.pk]),
    } for p in proyectos]}


def resumen_proyecto(usuario, proyecto):
    p = _proyecto(usuario, proyecto)
    requisitos = p.requisitos.order_by()

    def conteo(campo, opciones):
        valores = dict(requisitos.values_list(campo).annotate(n=Count('pk')))
        return {etiqueta: valores.get(valor, 0) for valor, etiqueta in opciones if valores.get(valor)}

    defectos = (requisitos.filter(defectos__resuelto=False)
                .values_list('defectos__tipo_defecto__nombre').annotate(n=Count('defectos')))
    observaciones = Observacion.objects.filter(requisito__proyecto=p, estado=EstadoObservacion.ABIERTA)
    versiones = p.versiones_srs.order_by('-generado_en')[:5]
    return {
        'codigo': p.codigo, 'nombre': p.nombre, 'cliente': p.cliente.nombre, 'descripcion': p.descripcion,
        'estado': p.get_estado_display(), 'total_requisitos': requisitos.count(),
        'por_estado': conteo('estado', EstadoFlujo.choices),
        'por_tipo': conteo('tipo', TipoRequisito.choices),
        'por_prioridad': conteo('prioridad', Prioridad.choices),
        'sin_validar': requisitos.filter(enunciado_final='').count(),
        'defectos_sin_resolver': dict(defectos),
        'observaciones_abiertas': [{'requisito': o.requisito.codigo, 'texto': o.texto, 'categoria': o.get_categoria_display()}
                                   for o in observaciones.select_related('requisito')[:15]],
        'versiones_srs': [{'version': v.numero_version, 'borrador': v.es_borrador,
                           'aprobada': bool(v.aprobado_por_id), 'fecha': f'{v.generado_en:%d/%m/%Y}'} for v in versiones],
        'url': reverse('proyectos:detalle', args=[p.pk]),
        'url_requisitos': reverse('requisitos:lista', args=[p.pk]),
        'url_srs': reverse('documentos:srs', args=[p.pk]),
    }


def buscar_requisitos(usuario, proyecto=None, estado=None, tipo=None, prioridad=None, texto=None,
                      con_defectos_abiertos=False, con_observaciones_abiertas=False, sin_validar=False):
    if proyecto:
        requisitos = Requisito.objects.filter(proyecto=_proyecto(usuario, proyecto))
    else:
        requisitos = Requisito.objects.filter(proyecto__in=proyectos_visibles(usuario))
    if estado:
        requisitos = requisitos.filter(estado=estado)
    if tipo:
        requisitos = requisitos.filter(tipo=tipo)
    if prioridad:
        requisitos = requisitos.filter(prioridad='' if prioridad == 'sin_prioridad' else prioridad)
    if texto:
        regex = patron(texto)
        requisitos = requisitos.filter(Q(codigo__iregex=regex) | Q(enunciado_final__iregex=regex)
                                       | Q(modulo__nombre__iregex=regex) | Q(fragmentos__texto__iregex=regex))
    if con_defectos_abiertos:
        requisitos = requisitos.filter(defectos__resuelto=False)
    if con_observaciones_abiertas:
        requisitos = requisitos.filter(observaciones__estado=EstadoObservacion.ABIERTA)
    if sin_validar:
        requisitos = requisitos.filter(enunciado_final='')
    requisitos = requisitos.distinct()
    total = requisitos.count()
    lista = requisitos.select_related('proyecto', 'modulo').order_by('proyecto__codigo', 'codigo')[:LIMITE_REQUISITOS]
    resultado = {'total': total, 'requisitos': [_req_breve(r) for r in lista]}
    if total > LIMITE_REQUISITOS:
        resultado['aviso'] = f'Se muestran {LIMITE_REQUISITOS} de {total}; usa filtros para acotar.'
    return resultado


def ver_requisito(usuario, proyecto, codigo):
    p = _proyecto(usuario, proyecto)
    r = (p.requisitos.select_related('proyecto', 'modulo', 'actor', 'patron_ears',
                                     'subcaracteristica_calidad__caracteristica_calidad')
         .filter(codigo__iexact=(codigo or '').strip()).first())
    if r is None:
        raise NoEncontrado(f'El proyecto {p.codigo} no tiene el requisito «{codigo}».')
    sub = r.subcaracteristica_calidad
    datos = _req_breve(r)
    datos.update({
        'actor': r.actor.nombre if r.actor else None, 'accion': r.accion, 'objeto': r.objeto,
        'condicion': r.condicion, 'patron_ears': r.patron_ears.nombre if r.patron_ears else None,
        'calidad_iso25010': f'{sub.caracteristica_calidad.nombre} / {sub.nombre}' if sub else None,
        # Atributos de ISO/IEC/IEEE 29148
        'justificacion': r.justificacion or None,
        'riesgo': r.get_riesgo_display() or None,
        'dificultad': r.get_dificultad_display() or None,
        'depende_de': [d.codigo for d in r.dependencias.order_by('codigo')],
        'requeridos_por': [d.codigo for d in r.dependientes.order_by('codigo')],
        'defectos': [{'tipo': d.tipo_defecto.nombre, 'termino': d.termino, 'detalle': d.detalle,
                      'severidad': d.get_severidad_display(), 'resuelto': d.resuelto}
                     for d in r.defectos.select_related('tipo_defecto')],
        'criterios': [{'dado': c.dado, 'cuando': c.cuando, 'entonces': c.entonces} for c in r.criterios.all()],
        'observaciones': [{'autor': o.autor.get_full_name() or o.autor.username, 'texto': o.texto,
                           'categoria': o.get_categoria_display(), 'estado': o.get_estado_display(),
                           'fecha': f'{o.creado_en:%d/%m/%Y}'} for o in r.observaciones.select_related('autor')],
        'texto_de_origen': [f.texto for f in r.fragmentos.all()],
    })
    return datos


def actividad_reciente(usuario, proyecto=None, limite=10):
    registros = RegistroActividad.objects.select_related('usuario', 'proyecto')
    if proyecto:
        registros = registros.filter(proyecto=_proyecto(usuario, proyecto))
    else:
        registros = registros.filter(proyecto__in=proyectos_visibles(usuario))
    limite = max(1, min(int(limite or 10), 30))
    return {'actividad': [{
        'quien': a.usuario.get_full_name() or a.usuario.username, 'que': a.descripcion,
        'proyecto': a.proyecto.codigo, 'fecha': f'{a.creado_en:%d/%m/%Y %H:%M}',
    } for a in registros[:limite]]}


FUNCIONES = {
    'listar_proyectos': listar_proyectos,
    'resumen_proyecto': resumen_proyecto,
    'buscar_requisitos': buscar_requisitos,
    'ver_requisito': ver_requisito,
    'actividad_reciente': actividad_reciente,
}


def ejecutar(usuario, nombre, argumentos):
    """Ejecuta una herramienta. Devuelve (texto_json, es_error)."""
    funcion = FUNCIONES.get(nombre)
    if funcion is None:
        return json.dumps({'error': f'Herramienta desconocida: {nombre}'}), True
    try:
        permitidos = DEFINICIONES[list(FUNCIONES).index(nombre)]['input_schema']['properties']
        argumentos = {k: v for k, v in (argumentos or {}).items() if k in permitidos}
        return json.dumps(funcion(usuario, **argumentos), ensure_ascii=False, default=str), False
    except NoEncontrado as error:
        return json.dumps({'error': str(error)}, ensure_ascii=False), True
    except (TypeError, ValueError) as error:
        return json.dumps({'error': f'Argumentos no válidos: {error}'}, ensure_ascii=False), True
