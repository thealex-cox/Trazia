"""
Avisos por correo del flujo de revisión (además de la campanita de la barra superior).

- Envío a revisión  -> a cada revisor, los requisitos que esperan el dictamen de SU función.
- Observación       -> a los analistas responsables del requisito.
- Aprobación final  -> a los analistas responsables del requisito.

Responsables de un requisito: los analistas a cargo de su módulo; si el módulo no tiene,
el analista líder; si el proyecto no tiene líder, todos sus analistas.
"""

from collections import defaultdict

from django.urls import reverse

from apps.core import correo
from apps.proyectos.models import RolMiembro


def responsables(requisito):
    proyecto = requisito.proyecto
    analistas = proyecto.proyectomiembro_set.filter(rol_en_proyecto=RolMiembro.ANALISTA).select_related('usuario')
    if requisito.modulo_id:
        del_modulo = [m.usuario for m in analistas.filter(modulos=requisito.modulo_id)]
        if del_modulo:
            return del_modulo
    lideres = [m.usuario for m in analistas.filter(es_lider=True)]
    return lideres or [m.usuario for m in analistas]


def _linea(requisito):
    texto = requisito.enunciado_final or ''
    return f'{requisito.codigo} · {texto[:140]}{"…" if len(texto) > 140 else ""}'


def enviados_a_revision(requisitos, analista):
    """Un correo por revisor con los requisitos recién enviados que esperan su dictamen."""
    from . import flujo
    por_proyecto = defaultdict(list)
    for r in requisitos:
        por_proyecto[r.proyecto].append(r)
    for proyecto, lista in por_proyecto.items():
        miembros = flujo.revisores_del_proyecto(proyecto)
        por_revisor = defaultdict(list)
        for r in lista:
            for fila in flujo.estado_revision(r, miembros):
                if not fila['dictamen']:
                    for revisor in fila['revisores']:
                        por_revisor[revisor].append(r)
        quien = analista.get_full_name() or analista.username
        for revisor, suyos in por_revisor.items():
            n = len(suyos)
            correo.avisar(
                [revisor], f'{n} requisito{"s" if n > 1 else ""} esperan tu revisión · {proyecto.codigo}',
                f'{n} requisito{"s" if n > 1 else ""} de {proyecto.nombre} esperan tu dictamen',
                f'{quien} {"los envió" if n > 1 else "lo envió"} a revisión. Revisa cada uno con la lista de '
                f'verificación de tu función y apruébalo u obsérvalo.',
                items=[_linea(r) for r in suyos],
                boton=('Abrir la bandeja de revisión', f'{reverse("revision:bandeja")}?proyecto={proyecto.pk}'),
                excluir=analista)


def observado(requisito, revisor, observacion):
    quien = revisor.get_full_name() or revisor.username
    correo.avisar(
        responsables(requisito), f'{requisito.codigo} fue observado · {requisito.proyecto.codigo}',
        f'{quien} observó {requisito.codigo}',
        f'Categoría: {observacion.get_categoria_display()}.\n«{observacion.texto}»\n\n'
        'Corrígelo, marca la observación como resuelta y vuelve a enviarlo a revisión.',
        items=[_linea(requisito)],
        boton=('Ver el requisito', reverse('requisitos:detalle', args=[requisito.proyecto_id, requisito.codigo])),
        excluir=revisor)


def aprobado(requisito, revisor):
    correo.avisar(
        responsables(requisito), f'{requisito.codigo} quedó aprobado · {requisito.proyecto.codigo}',
        f'{requisito.codigo} quedó aprobado',
        'Todas las funciones de revisión aprobaron el requisito. Ya puede formar parte de la versión final del SRS.',
        items=[_linea(requisito)],
        boton=('Ver el requisito', reverse('requisitos:detalle', args=[requisito.proyecto_id, requisito.codigo])),
        excluir=revisor)
