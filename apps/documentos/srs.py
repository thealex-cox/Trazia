"""
Fase 6 · Compilación documental: arma el contenido del SRS (ISO/IEC/IEEE 29148).

El contenido se arma UNA vez como una estructura neutra (Documento ->
Seccion -> bloques) y luego se dibuja en tres formatos: vista previa HTML,
DOCX y PDF (apps/documentos/exportar.py). Así los tres siempre coinciden.

Tipos de bloque:
    Subtitulo(texto)
    Parrafo(texto)
    Lista(elementos)
    RequisitoBloque(codigo, enunciado, detalles, criterios)
    Tabla(encabezados, filas)
"""

from collections import OrderedDict
from dataclasses import dataclass, field

from django.utils import timezone

from apps.core.opciones import EstadoFlujo
from apps.requisitos.models import TipoRequisito

# Números del catálogo SeccionSrs
INTRODUCCION, DESCRIPCION, FUNCIONALES, NO_FUNCIONALES, TRAZABILIDAD, GLOSARIO = 1, 2, 3, 4, 5, 6


@dataclass
class Subtitulo:
    texto: str
    tipo: str = 'subtitulo'


@dataclass
class Parrafo:
    texto: str
    tipo: str = 'parrafo'


@dataclass
class Lista:
    elementos: list
    tipo: str = 'lista'


@dataclass
class RequisitoBloque:
    codigo: str
    enunciado: str
    detalles: str
    criterios: list           # [(dado, cuando, entonces)]
    tipo: str = 'requisito'


@dataclass
class Tabla:
    encabezados: list
    filas: list
    anchos: list = None       # pesos relativos de cada columna (None = iguales)
    tipo: str = 'tabla'


@dataclass
class Seccion:
    numero: int
    titulo: str
    bloques: list = field(default_factory=list)


@dataclass
class Documento:
    titulo: str
    cliente: str
    version: str
    fecha: str
    es_borrador: bool
    secciones: list


def _requisitos(proyecto):
    return list(proyecto.requisitos.select_related(
        'modulo', 'actor', 'patron_ears', 'subcaracteristica_calidad__caracteristica_calidad',
    ).prefetch_related('criterios', 'fragmentos__fuente_texto').order_by('codigo'))


def _bloque_requisito(r):
    detalles = [f'Prioridad: {r.get_prioridad_display() or "—"}']
    if r.patron_ears:
        detalles.append(f'Patrón EARS: {r.patron_ears}')
    if r.tipo == TipoRequisito.NO_FUNCIONAL and r.subcaracteristica_calidad:
        detalles.append(f'ISO/IEC 25010: {r.subcaracteristica_calidad.nombre}')
    if r.actor:
        detalles.append(f'Actor: {r.actor}')
    detalles.append(f'Estado: {r.get_estado_display()}')
    return RequisitoBloque(
        codigo=r.codigo,
        enunciado=r.enunciado_final or '(Pendiente de normalizar en EARS.)',
        detalles=' · '.join(detalles),
        criterios=[(c.dado, c.cuando, c.entonces) for c in r.criterios.all()])


def _agrupar(requisitos, clave):
    grupos = OrderedDict()
    for r in sorted(requisitos, key=lambda r: (clave(r), r.codigo)):
        grupos.setdefault(clave(r), []).append(r)
    return grupos


def _introduccion(proyecto, requisitos):
    fuentes = proyecto.fuentes.select_related('tipo_fuente').order_by('creado_en')
    return [
        Subtitulo('Propósito'),
        Parrafo(f'Este documento especifica los requisitos de software del proyecto «{proyecto.nombre}» '
                f'para {proyecto.cliente}. Los requisitos se obtuvieron a partir de textos no estructurados '
                f'(minutas, entrevistas y notas) procesados con un pipeline de formalización asistida y '
                f'validados por el equipo de análisis.'),
        Subtitulo('Alcance'),
        Parrafo(proyecto.descripcion or 'El alcance corresponde a los requisitos listados en las secciones siguientes.'),
        Subtitulo('Fuentes'),
        Lista([f'{f} ({f.tipo_fuente}{", " + f.fecha_fuente.strftime("%d/%m/%Y") if f.fecha_fuente else ""})'
               for f in fuentes] or ['Sin fuentes registradas.']),
        Subtitulo('Convenciones'),
        Lista(['Los enunciados siguen la sintaxis EARS (Easy Approach to Requirements Syntax).',
               'La prioridad se expresa con MoSCoW: Must, Should, Could, Won\'t.',
               'Los requisitos no funcionales se clasifican según ISO/IEC 25010.',
               'Los identificadores RF-### corresponden a requisitos funcionales y RNF-### a no funcionales.']),
    ]


def _descripcion(proyecto, requisitos):
    funcionales = sum(1 for r in requisitos if r.tipo == TipoRequisito.FUNCIONAL)
    aprobados = sum(1 for r in requisitos if r.estado == EstadoFlujo.APROBADO)
    modulos = _agrupar([r for r in requisitos if r.modulo], lambda r: r.modulo.nombre)
    return [
        Subtitulo('Actores del sistema'),
        Lista([a.nombre for a in proyecto.actores.exclude(nombre__iexact='Sistema')]
              or ['No se identificaron actores.']),
        Subtitulo('Módulos'),
        Tabla(['Módulo', 'Requisitos'], [[m, str(len(rs))] for m, rs in modulos.items()], [4, 1])
        if modulos else Parrafo('Los requisitos aún no se han organizado en módulos.'),
        Subtitulo('Resumen'),
        Parrafo(f'La especificación contiene {len(requisitos)} requisitos: {funcionales} funcionales y '
                f'{len(requisitos) - funcionales} no funcionales. {aprobados} están aprobados por el revisor.'),
    ]


def _funcionales(requisitos):
    bloques = []
    funcionales = [r for r in requisitos if r.tipo == TipoRequisito.FUNCIONAL]
    for modulo, grupo in _agrupar(funcionales, lambda r: r.modulo.nombre if r.modulo else 'Sin módulo').items():
        bloques.append(Subtitulo(modulo))
        bloques.extend(_bloque_requisito(r) for r in grupo)
    return bloques or [Parrafo('No hay requisitos funcionales.')]


def _no_funcionales(requisitos):
    bloques = []
    no_funcionales = [r for r in requisitos if r.tipo == TipoRequisito.NO_FUNCIONAL]
    clave = (lambda r: r.subcaracteristica_calidad.caracteristica_calidad.nombre
             if r.subcaracteristica_calidad else 'Sin clasificar')
    for caracteristica, grupo in _agrupar(no_funcionales, clave).items():
        bloques.append(Subtitulo(caracteristica))
        bloques.extend(_bloque_requisito(r) for r in grupo)
    return bloques or [Parrafo('No hay requisitos no funcionales.')]


def _trazabilidad(requisitos):
    filas = []
    for r in requisitos:
        fragmentos = list(r.fragmentos.all())
        fuente = ', '.join(sorted({str(f.fuente_texto) for f in fragmentos})) or '—'
        origen = ' / '.join(f'«{f.texto}»' for f in fragmentos) or '—'
        filas.append([r.codigo, fuente, origen, r.modulo.nombre if r.modulo else '—', r.get_estado_display()])
    return [Parrafo('Relación entre cada requisito y el fragmento del texto original del que proviene.'),
            Tabla(['ID', 'Fuente', 'Texto de origen', 'Módulo', 'Estado'], filas, [1.1, 1.8, 4.2, 1.8, 1.3])]


def _glosario(proyecto):
    terminos = [[t.termino, t.definicion] for t in proyecto.glosario.all()]
    if not terminos:
        return [Parrafo('No se han definido términos en el glosario.')]
    return [Tabla(['Término', 'Definición'], terminos, [1, 2.6])]


def armar(proyecto, secciones, version='', es_borrador=None, fecha=None):
    """
    Construye el Documento. `secciones` es una lista de SeccionSrs (en orden);
    se numeran de nuevo de forma consecutiva según las que se incluyan.
    """
    requisitos = _requisitos(proyecto)
    if es_borrador is None:
        es_borrador = not requisitos or any(r.estado != EstadoFlujo.APROBADO for r in requisitos)
    constructores = {
        INTRODUCCION: lambda: _introduccion(proyecto, requisitos),
        DESCRIPCION: lambda: _descripcion(proyecto, requisitos),
        FUNCIONALES: lambda: _funcionales(requisitos),
        NO_FUNCIONALES: lambda: _no_funcionales(requisitos),
        TRAZABILIDAD: lambda: _trazabilidad(requisitos),
        GLOSARIO: lambda: _glosario(proyecto),
    }
    contenido = [Seccion(i, s.titulo, constructores[s.numero]())
                 for i, s in enumerate(secciones, start=1) if s.numero in constructores]
    fecha = fecha or timezone.localdate()
    return Documento(titulo=proyecto.nombre, cliente=str(proyecto.cliente), version=version or 'vista previa',
                     fecha=fecha.strftime('%d/%m/%Y'), es_borrador=es_borrador, secciones=contenido)
