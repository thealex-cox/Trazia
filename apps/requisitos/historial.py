"""
Historial de cambios de cada requisito (control de cambios, ISO/IEC/IEEE 29148).

`capturar` toma una foto del requisito (enunciado, atributos, criterios y estado) y la guarda
como VersionRequisito si cambió algo desde la última. Se llama sola desde
`apps.core.actividad.registrar` cada vez que una acción de la bitácora menciona un requisito,
así cualquier pantalla que ya registra su acción queda cubierta sin código extra.

`comparar` devuelve las diferencias entre dos fotos, listas para mostrar.
"""

import difflib

from django.db import transaction
from django.db.models import Max
from django.utils.html import escape
from django.utils.safestring import mark_safe

# Campos de la foto, en el orden en que se muestran
CAMPOS = [
    ('enunciado', 'Enunciado'),
    ('estado', 'Estado'),
    ('tipo', 'Tipo'),
    ('caracteristica', 'Característica ISO/IEC 25010'),
    ('patron', 'Patrón EARS'),
    ('modulo', 'Módulo'),
    ('prioridad', 'Prioridad'),
    ('actor', 'Actor'),
    ('justificacion', 'Justificación'),
    ('riesgo', 'Riesgo'),
    ('dificultad', 'Dificultad'),
    ('dependencias', 'Depende de'),
]


def foto(requisito):
    """Estado actual del requisito, leído de la base de datos (no de cachés de la instancia)."""
    from .models import CriterioAceptacion, Requisito
    r = (Requisito.objects.select_related('modulo', 'patron_ears', 'actor',
                                          'subcaracteristica_calidad__caracteristica_calidad')
         .get(pk=requisito.pk))
    sub = r.subcaracteristica_calidad
    # Atributos de ISO 29148 agregados después: solo entran en la foto si tienen valor, así las fotos
    # anteriores siguen siendo iguales a las nuevas mientras nadie los complete (no se crean versiones vacías)
    opcionales = {
        'justificacion': r.justificacion,
        'riesgo': r.get_riesgo_display() if r.riesgo else '',
        'dificultad': r.get_dificultad_display() if r.dificultad else '',
        'dependencias': ', '.join(r.dependencias.order_by('codigo').values_list('codigo', flat=True)),
    }
    return {
        **{campo: valor for campo, valor in opcionales.items() if valor},
        'enunciado': r.enunciado_final,
        'estado': r.get_estado_display(),
        'estado_valor': r.estado,
        'tipo': r.get_tipo_display(),
        'caracteristica': f'{sub.caracteristica_calidad.nombre} / {sub.nombre}' if sub else '',
        'patron': r.patron_ears.nombre if r.patron_ears else '',
        'modulo': r.modulo.nombre if r.modulo else '',
        'prioridad': r.get_prioridad_display() if r.prioridad else '',
        'actor': r.actor.nombre if r.actor else '',
        'criterios': [{'dado': c.dado, 'cuando': c.cuando, 'entonces': c.entonces}
                      for c in CriterioAceptacion.objects.filter(requisito_id=r.pk).order_by('orden', 'pk')],
    }


@transaction.atomic
def capturar(requisito, usuario, accion, motivo):
    """Guarda una versión si el requisito cambió desde la última. Devuelve la versión creada o None."""
    from .models import Requisito, VersionRequisito
    if not Requisito.objects.filter(pk=requisito.pk).exists():  # se eliminó (p. ej. «no es un requisito»)
        return None
    datos = foto(requisito)
    ultima = VersionRequisito.objects.select_for_update().filter(requisito_id=requisito.pk).order_by('-numero').first()
    if ultima and ultima.datos == datos:
        return None
    numero = (VersionRequisito.objects.filter(requisito_id=requisito.pk).aggregate(n=Max('numero'))['n'] or 0) + 1
    return VersionRequisito.objects.create(
        requisito_id=requisito.pk, numero=numero,
        ronda_revision=Requisito.objects.values_list('ronda_revision', flat=True).get(pk=requisito.pk),
        autor=usuario if usuario and usuario.is_authenticated else None,
        accion=accion[:60], motivo=motivo[:255], datos=datos)


# --- Comparación ---

def _texto_criterio(c):
    return f"Dado {c['dado']} · Cuando {c['cuando']} · Entonces {c['entonces']}"


def resaltar_cambios(antes, despues):
    """HTML del texto nuevo con lo agregado en <ins> y lo quitado en <del>, palabra por palabra."""
    a, b = (antes or '').split(), (despues or '').split()
    partes = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == 'equal':
            partes.append(escape(' '.join(a[i1:i2])))
            continue
        if op in ('delete', 'replace'):
            partes.append(f'<del>{escape(" ".join(a[i1:i2]))}</del>')
        if op in ('insert', 'replace'):
            partes.append(f'<ins>{escape(" ".join(b[j1:j2]))}</ins>')
    return mark_safe(' '.join(partes))


def comparar(antes, despues):
    """
    Diferencias entre dos fotos (`antes` puede ser None: primera versión).
    Devuelve [{'campo', 'etiqueta', 'antes', 'despues', 'resaltado'?}] solo con lo que cambió;
    los criterios se informan como agregados, quitados o modificados.
    """
    antes = antes or {}
    cambios = []
    for campo, etiqueta in CAMPOS:
        a, d = antes.get(campo, ''), despues.get(campo, '')
        if a != d:
            cambio = {'campo': campo, 'etiqueta': etiqueta, 'antes': a, 'despues': d}
            if campo == 'enunciado' and a and d:
                cambio['resaltado'] = resaltar_cambios(a, d)
            cambios.append(cambio)

    previos = [_texto_criterio(c) for c in antes.get('criterios', [])]
    nuevos = [_texto_criterio(c) for c in despues.get('criterios', [])]
    if previos != nuevos:
        detalle = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, previos, nuevos, autojunk=False).get_opcodes():
            if op == 'replace' and i2 - i1 == j2 - j1:
                detalle += [{'tipo': 'modificado', 'antes': previos[i], 'despues': nuevos[j],
                             'resaltado': resaltar_cambios(previos[i], nuevos[j])}
                            for i, j in zip(range(i1, i2), range(j1, j2))]
                continue
            if op in ('delete', 'replace'):
                detalle += [{'tipo': 'quitado', 'antes': t} for t in previos[i1:i2]]
            if op in ('insert', 'replace'):
                detalle += [{'tipo': 'agregado', 'despues': t} for t in nuevos[j1:j2]]
        cambios.append({'campo': 'criterios', 'etiqueta': 'Criterios de aceptación', 'criterios': detalle})
    return cambios


def linea_de_tiempo(requisito):
    """Versiones del requisito, de la más reciente a la primera, cada una con sus cambios respecto a la anterior."""
    versiones = list(requisito.versiones.select_related('autor__perfil').order_by('numero'))
    anterior = None
    for v in versiones:
        v.cambios = comparar(anterior, v.datos)
        v.es_primera = anterior is None
        anterior = v.datos
    return versiones[::-1]
