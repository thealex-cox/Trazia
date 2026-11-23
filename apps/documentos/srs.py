"""
Fase 6 · Compilación documental: arma el contenido del SRS según el esquema
de la cláusula 9.6 de ISO/IEC/IEEE 29148:2018.

    Preliminares: portada, control de versiones, firmas (elaboró / revisó / aprobó) e índice
    1. Introducción            1.1 Propósito · 1.2 Alcance · 1.3 Visión general del producto
                               (perspectiva, funciones, usuarios, limitaciones) · 1.4 Definiciones
    2. Referencias
    3. Requisitos específicos  3.1 Interfaces externas · 3.2 Funciones · 3.3 Usabilidad ·
                               3.4 Rendimiento · 3.5 Base de datos lógica · 3.6 Restricciones de diseño ·
                               3.7 Atributos del sistema · 3.8 Información de soporte
    4. Verificación            método y criterio de aceptación de cada requisito
    5. Apéndices               supuestos y dependencias · acrónimos · matriz de trazabilidad

Los requisitos no funcionales van al apartado de la sección 3 que corresponde
a su característica de ISO/IEC 25010 (ver APARTADO_POR_CARACTERISTICA).

El contenido se arma UNA vez como una estructura neutra (Documento ->
Seccion -> bloques) y luego se dibuja en tres formatos: vista previa HTML,
DOCX y PDF (apps/documentos/exportar.py). Así los tres siempre coinciden.
Al generar una versión, la estructura se guarda (a_dict) para volver a
dibujarla después con las firmas sin que cambie el contenido (desde_dict).

Tipos de bloque:
    Subtitulo(texto, nivel)      nivel 2 = 3.1, nivel 3 = 3.2.1
    Parrafo(texto)
    Lista(elementos)
    RequisitoBloque(codigo, enunciado, detalles, criterios, atributos)
                                 se dibuja como ficha de atributos (ISO/IEC/IEEE 29148, 5.2.8)
    Tabla(encabezados, filas, anchos)
"""

from collections import OrderedDict
from dataclasses import asdict, dataclass, field

from django.db.models import Max
from django.utils import timezone

from apps.core.opciones import EstadoFlujo
from apps.requisitos.models import Prioridad, TipoRequisito

# Números del catálogo SeccionSrs (cláusula 9.6 de ISO/IEC/IEEE 29148)
INTRODUCCION, REFERENCIAS, REQUISITOS, VERIFICACION, APENDICES = 1, 2, 3, 4, 5

NORMA = 'ISO/IEC/IEEE 29148:2018'

# Apartado de la sección 3 al que va cada característica de ISO/IEC 25010 (las demás, a 3.7)
INTERFACES, FUNCIONES, USABILIDAD, RENDIMIENTO, BASE_DATOS, RESTRICCIONES, ATRIBUTOS, SOPORTE = range(1, 9)
APARTADO_POR_CARACTERISTICA = {
    'Compatibilidad': INTERFACES,
    'Usabilidad': USABILIDAD,
    'Eficiencia de desempeño': RENDIMIENTO,
}
SIN_REQUISITOS = 'No se identificaron requisitos de este tipo en las fuentes analizadas.'

ACRONIMOS = [
    ('EARS', 'Easy Approach to Requirements Syntax: sintaxis guiada para redactar requisitos.'),
    ('IEC', 'International Electrotechnical Commission.'),
    ('IEEE', 'Institute of Electrical and Electronics Engineers.'),
    ('ISO', 'International Organization for Standardization.'),
    ('MoSCoW', 'Técnica de priorización: Must, Should, Could, Won\'t.'),
    ('RF', 'Requisito funcional.'),
    ('RNF', 'Requisito no funcional.'),
    ('SRS', 'Software Requirements Specification (especificación de requisitos de software).'),
]

METODOS_VERIFICACION = [
    'Inspección: revisión del requisito o del producto sin ejecutarlo.',
    'Análisis: verificación mediante cálculos, modelos o simulaciones.',
    'Demostración: el usuario comprueba la funcionalidad operando el sistema.',
    'Prueba: ejecución del sistema con datos y condiciones definidas (criterios Dado-Cuando-Entonces).',
]


@dataclass
class Subtitulo:
    texto: str
    nivel: int = 2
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
    detalles: str             # línea de detalles del formato anterior (versiones generadas antes de la ficha)
    criterios: list           # [(dado, cuando, entonces)]
    tipo: str = 'requisito'
    # Ficha de atributos de ISO/IEC/IEEE 29148 (5.2.8): [[atributo, valor], ...]. None = formato anterior
    atributos: list = None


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
    codigo: str
    version: str
    fecha: str
    es_borrador: bool
    secciones: list
    # Preliminares
    historial: list = field(default_factory=list)   # filas: versión, fecha, autor, descripción, estado
    firmas: list = field(default_factory=list)      # filas: tipo, nombre, cargo, firma
    verificacion: dict = None                       # {'codigo', 'url', 'hash'} en el PDF firmado

    def indice(self):
        """Títulos numerados de secciones y apartados (para el índice)."""
        return [(numero, bloque.texto if bloque else seccion.titulo, 1 if bloque is None else bloque.nivel)
                for seccion, bloque, numero in numerar(self) if bloque is None or bloque.tipo == 'subtitulo']


def numerar(documento):
    """Recorre el documento devolviendo (seccion, bloque, numero): 3 para la sección, 3.2 y 3.2.1 para subtítulos."""
    for seccion in documento.secciones:
        sub = subsub = 0
        yield seccion, None, f'{seccion.numero}.'
        for bloque in seccion.bloques:
            numero = None
            if bloque.tipo == 'subtitulo':
                if bloque.nivel == 2:
                    sub, subsub = sub + 1, 0
                    numero = f'{seccion.numero}.{sub}'
                else:
                    subsub += 1
                    numero = f'{seccion.numero}.{sub}.{subsub}'
            yield seccion, bloque, numero


# --- Guardar y recuperar la estructura (para dibujarla de nuevo con las firmas) ---

_BLOQUES = {'subtitulo': Subtitulo, 'parrafo': Parrafo, 'lista': Lista, 'requisito': RequisitoBloque,
            'tabla': Tabla}


def a_dict(documento):
    return asdict(documento)


def desde_dict(datos):
    datos = dict(datos)
    datos['secciones'] = [
        Seccion(s['numero'], s['titulo'], [_BLOQUES[b['tipo']](**b) for b in s['bloques']])
        for s in datos['secciones']]
    for bloque in (b for s in datos['secciones'] for b in s.bloques if b.tipo == 'requisito'):
        bloque.criterios = [tuple(c) for c in bloque.criterios]  # las versiones antiguas no traen `atributos`
    return Documento(**datos)


# --- Contenido ---

def _requisitos(proyecto):
    return list(proyecto.requisitos.select_related(
        'modulo', 'actor', 'patron_ears', 'subcaracteristica_calidad__caracteristica_calidad',
    ).prefetch_related('criterios', 'fragmentos__fuente_texto__tipo_fuente', 'dependencias')
        .annotate(ultima_version=Max('versiones__numero')).order_by('codigo'))


def _caracteristica(r):
    return r.subcaracteristica_calidad.caracteristica_calidad.nombre if r.subcaracteristica_calidad else ''


# Prioridad del interesado (ISO/IEC/IEEE 29148, 5.2.8) expresada con MoSCoW
PRIORIDAD_DESCRITA = {
    Prioridad.MUST: 'Must · imprescindible para esta versión',
    Prioridad.SHOULD: 'Should · importante, pero no imprescindible',
    Prioridad.COULD: 'Could · deseable si hay tiempo y recursos',
    Prioridad.WONT: 'Won\'t · fuera del alcance de esta versión',
}


def _fuentes_de(r):
    """Textos de origen del requisito: «Texto directo #1 (Minuta de reunión, 28/09/2026)»."""
    fuentes = {}
    for fragmento in r.fragmentos.all():
        f = fragmento.fuente_texto
        fecha = f', {f.fecha_fuente:%d/%m/%Y}' if f.fecha_fuente else ''
        fuentes[f.pk] = f'{f} ({f.tipo_fuente}{fecha})'
    return '; '.join(fuentes.values()) or '—'


def atributos_iso(r):
    """
    Ficha del requisito con los atributos de ISO/IEC/IEEE 29148 (5.2.8) que registra Trazia:
    identificación, tipo, prioridad, justificación, riesgo, dificultad, dependencias, fuente,
    verificación y estado (con la versión del control de cambios). Los atributos que el analista
    no completó no se muestran.
    """
    if r.tipo == TipoRequisito.NO_FUNCIONAL:
        sub = r.subcaracteristica_calidad
        tipo = (f'No funcional · ISO/IEC 25010: {sub.caracteristica_calidad.nombre} › {sub.nombre}' if sub
                else 'No funcional')
    else:
        tipo = 'Funcional'
    criterios = len(r.criterios.all())
    verificacion = metodo_verificacion(r) + (
        f' · {criterios} criterio{"s" if criterios != 1 else ""} de aceptación' if criterios
        else ' · sin criterios de aceptación')
    estado = r.get_estado_display() + (f' · versión {r.ultima_version}' if getattr(r, 'ultima_version', None)
                                       else '')
    filas = [['Tipo', tipo]]
    if r.patron_ears:
        filas.append(['Patrón EARS', str(r.patron_ears)])
    filas.append(['Prioridad (MoSCoW)', PRIORIDAD_DESCRITA.get(r.prioridad, 'Sin asignar')])
    if r.justificacion:
        filas.append(['Justificación', r.justificacion])
    if r.riesgo:
        filas.append(['Riesgo', r.get_riesgo_display()])
    if r.dificultad:
        filas.append(['Dificultad', r.get_dificultad_display()])
    dependencias = sorted(d.codigo for d in r.dependencias.all())
    if dependencias:
        filas.append(['Depende de', ', '.join(dependencias)])
    if r.actor:
        filas.append(['Actor', str(r.actor)])
    if r.modulo:
        filas.append(['Módulo', r.modulo.nombre])
    filas += [['Fuente', _fuentes_de(r)], ['Método de verificación', verificacion], ['Estado', estado]]
    return filas


def _bloque_requisito(r):
    return RequisitoBloque(
        codigo=r.codigo,
        enunciado=r.enunciado_final or '(Pendiente de normalizar en EARS.)',
        detalles='',
        criterios=[(c.dado, c.cuando, c.entonces) for c in r.criterios.all()],
        atributos=atributos_iso(r))


def _agrupar(requisitos, clave):
    grupos = OrderedDict()
    for r in sorted(requisitos, key=lambda r: (clave(r), r.codigo)):
        grupos.setdefault(clave(r), []).append(r)
    return grupos


def _glosario(proyecto):
    terminos = [[t.termino, t.definicion] for t in proyecto.glosario.all()]
    return Tabla(['Término', 'Definición'], terminos, [1, 2.6]) if terminos else \
        Parrafo('No se han definido términos en el glosario del proyecto.')


def _introduccion(proyecto, requisitos):
    funcionales = [r for r in requisitos if r.tipo == TipoRequisito.FUNCIONAL]
    modulos = _agrupar([r for r in funcionales if r.modulo], lambda r: r.modulo.nombre)
    excluidos = [r for r in requisitos if r.prioridad == Prioridad.WONT]
    actores = [a.nombre for a in proyecto.actores.exclude(nombre__iexact='Sistema')]
    fuentes = proyecto.fuentes.count()
    return [
        Subtitulo('Propósito'),
        Parrafo(f'Este documento especifica los requisitos de software del proyecto «{proyecto.nombre}» para '
                f'{proyecto.cliente}. Está dirigido al cliente, al equipo de análisis, a los revisores y al equipo '
                f'de desarrollo, y sirve como base acordada para el diseño, la construcción y la verificación '
                f'del sistema.'),
        Subtitulo('Alcance'),
        Parrafo(proyecto.descripcion or 'El alcance corresponde a los requisitos especificados en la sección 3.'),
        Parrafo(f'La especificación contiene {len(requisitos)} requisitos: {len(funcionales)} funcionales y '
                f'{len(requisitos) - len(funcionales)} no funcionales.'),
        Subtitulo('Visión general del producto'),
        Subtitulo('Perspectiva del producto', 3),
        Parrafo(f'El sistema se especifica a partir de {fuentes} fuente(s) de información del cliente '
                f'(minutas, entrevistas y notas), procesadas con un pipeline de formalización asistida y '
                f'validadas por el equipo de análisis y los revisores del proyecto.'),
        Subtitulo('Funciones del producto', 3),
        Tabla(['Módulo', 'Requisitos funcionales'], [[m, str(len(rs))] for m, rs in modulos.items()], [4, 1])
        if modulos else Parrafo('Los requisitos funcionales aún no se han organizado en módulos.'),
        Subtitulo('Características de los usuarios', 3),
        Lista(actores) if actores else Parrafo('No se identificaron actores en las fuentes.'),
        Subtitulo('Limitaciones', 3),
        Lista([f'{r.codigo}: {r.enunciado_final or "(sin normalizar)"}' for r in excluidos])
        if excluidos else Parrafo('No se registraron requisitos excluidos (prioridad Won\'t) en esta versión.'),
        Parrafo('Los requisitos con prioridad Won\'t quedan fuera del alcance de esta versión.')
        if excluidos else Parrafo('Las limitaciones regulatorias, de hardware o de interfaz se especifican, '
                                  'si existen, en la sección 3.'),
        Subtitulo('Definiciones'),
        _glosario(proyecto),
    ]


def _referencias(proyecto):
    fuentes = proyecto.fuentes.select_related('tipo_fuente').order_by('creado_en')
    return [
        Subtitulo('Normas y técnicas'),
        Lista([f'{NORMA}. Systems and software engineering — Life cycle processes — Requirements engineering.',
               'ISO/IEC 25010:2011. Systems and software Quality Requirements and Evaluation (SQuaRE) — '
               'System and software quality models.',
               'Mavin, A. et al. (2009). Easy Approach to Requirements Syntax (EARS). IEEE RE\'09.',
               'DSDM Consortium. Técnica de priorización MoSCoW.']),
        Subtitulo('Documentos fuente del proyecto'),
        Lista([f'{f} ({f.tipo_fuente}{", " + f.fecha_fuente.strftime("%d/%m/%Y") if f.fecha_fuente else ""})'
               for f in fuentes] or ['Sin fuentes registradas.']),
    ]


def _bloques_o_vacio(requisitos, agrupar_por=None):
    if not requisitos:
        return [Parrafo(SIN_REQUISITOS)]
    if agrupar_por is None:
        return [_bloque_requisito(r) for r in requisitos]
    bloques = []
    for grupo, lista in _agrupar(requisitos, agrupar_por).items():
        bloques.append(Subtitulo(grupo, 3))
        bloques.extend(_bloque_requisito(r) for r in lista)
    return bloques


def _especificos(requisitos):
    funcionales = [r for r in requisitos if r.tipo == TipoRequisito.FUNCIONAL]
    por_apartado = {}
    for r in requisitos:
        if r.tipo == TipoRequisito.NO_FUNCIONAL:
            por_apartado.setdefault(APARTADO_POR_CARACTERISTICA.get(_caracteristica(r), ATRIBUTOS), []).append(r)
    return [
        Subtitulo('Interfaces externas'),
        *_bloques_o_vacio(por_apartado.get(INTERFACES, [])),
        Subtitulo('Funciones'),
        *_bloques_o_vacio(funcionales, lambda r: r.modulo.nombre if r.modulo else 'Sin módulo'),
        Subtitulo('Requisitos de usabilidad'),
        *_bloques_o_vacio(por_apartado.get(USABILIDAD, [])),
        Subtitulo('Requisitos de rendimiento'),
        *_bloques_o_vacio(por_apartado.get(RENDIMIENTO, [])),
        Subtitulo('Requisitos lógicos de la base de datos'),
        Parrafo(SIN_REQUISITOS),
        Subtitulo('Restricciones de diseño'),
        Parrafo(SIN_REQUISITOS),
        Subtitulo('Atributos del sistema de software'),
        *_bloques_o_vacio(por_apartado.get(ATRIBUTOS, []), lambda r: _caracteristica(r) or 'Sin clasificar'),
        Subtitulo('Información de soporte'),
        Parrafo('Los criterios de aceptación y el método de verificación de cada requisito están en la sección 4. '
                'La relación de cada requisito con el texto del que proviene está en la matriz de trazabilidad '
                '(sección 5).'),
    ]


def metodo_verificacion(r):
    """Método de verificación de ISO 29148 que corresponde al requisito."""
    if _caracteristica(r) == 'Usabilidad':
        return 'Demostración'
    if r.criterios.all():
        return 'Prueba'
    return 'Inspección'


def _verificacion(requisitos):
    filas = []
    for r in requisitos:
        criterios = '; '.join(f'Dado {d}, cuando {c}, entonces {t}' for d, c, t in
                              ((c.dado, c.cuando, c.entonces) for c in r.criterios.all()))
        filas.append([r.codigo, metodo_verificacion(r), criterios or 'Sin criterios de aceptación definidos.'])
    return [
        Subtitulo('Métodos de verificación'),
        Lista(METODOS_VERIFICACION),
        Subtitulo('Verificación de cada requisito'),
        Tabla(['ID', 'Método', 'Criterio de aceptación'], filas, [1, 1.3, 6]) if filas else Parrafo(SIN_REQUISITOS),
    ]


def _apendices(proyecto, requisitos):
    filas = []
    for r in requisitos:
        fragmentos = list(r.fragmentos.all())
        fuente = ', '.join(sorted({str(f.fuente_texto) for f in fragmentos})) or '—'
        origen = ' / '.join(f'«{f.texto}»' for f in fragmentos) or '—'
        filas.append([r.codigo, fuente, origen, r.modulo.nombre if r.modulo else '—', r.get_estado_display()])
    return [
        Subtitulo('Supuestos y dependencias'),
        Lista(['Los requisitos se derivan de las fuentes listadas en la sección 2 y reflejan lo expresado por '
               'el cliente en ellas.',
               'Las prioridades MoSCoW y los criterios de aceptación fueron validados por el equipo de análisis.',
               'Cada requisito aprobado cuenta con el dictamen favorable de las funciones de revisión asignadas '
               'al proyecto.']),
        Subtitulo('Acrónimos y abreviaturas'),
        Tabla(['Acrónimo', 'Significado'], [list(a) for a in ACRONIMOS], [1, 4]),
        Subtitulo('Matriz de trazabilidad'),
        Parrafo('Relación entre cada requisito y el fragmento del texto original del que proviene.'),
        Tabla(['ID', 'Fuente', 'Texto de origen', 'Módulo', 'Estado'], filas, [1.1, 1.8, 4.2, 1.8, 1.3])
        if filas else Parrafo(SIN_REQUISITOS),
    ]


def control_de_versiones(proyecto, version_nueva=None, autor='', fecha=None, es_borrador=True):
    """Filas del control de versiones: las anteriores y, si se indica, la que se está generando."""
    filas = [[v.numero_version, f'{timezone.localtime(v.generado_en):%d/%m/%Y}',
              v.generado_por.get_full_name() or v.generado_por.username,
              'Borrador' if v.es_borrador else 'Versión definitiva',
              f'Aprobada por {v.aprobado_por.get_full_name() or v.aprobado_por.username}' if v.aprobado_por
              else '—']
             for v in proyecto.versiones_srs.select_related('generado_por', 'aprobado_por').order_by('generado_en')]
    if version_nueva:
        filas.append([version_nueva, f'{fecha:%d/%m/%Y}', autor,
                      'Borrador' if es_borrador else 'Versión definitiva', '—'])
    return filas


def armar(proyecto, secciones, version='', es_borrador=None, fecha=None, autor='', firmas=None):
    """
    Construye el Documento. `secciones` es una lista de SeccionSrs (en orden);
    se numeran de nuevo de forma consecutiva según las que se incluyan.
    `firmas` son las filas del bloque de firmas (ver apps/documentos/firmas.py).
    """
    requisitos = _requisitos(proyecto)
    if es_borrador is None:
        es_borrador = not requisitos or any(r.estado != EstadoFlujo.APROBADO for r in requisitos)
    constructores = {
        INTRODUCCION: lambda: _introduccion(proyecto, requisitos),
        REFERENCIAS: lambda: _referencias(proyecto),
        REQUISITOS: lambda: _especificos(requisitos),
        VERIFICACION: lambda: _verificacion(requisitos),
        APENDICES: lambda: _apendices(proyecto, requisitos),
    }
    contenido = [Seccion(i, s.titulo, constructores[s.numero]())
                 for i, s in enumerate((s for s in secciones if s.numero in constructores), start=1)]
    fecha = fecha or timezone.localdate()
    return Documento(
        titulo=proyecto.nombre, cliente=str(proyecto.cliente), codigo=proyecto.codigo,
        version=version or 'vista previa', fecha=fecha.strftime('%d/%m/%Y'), es_borrador=es_borrador,
        secciones=contenido,
        historial=control_de_versiones(proyecto, version or None, autor, fecha, es_borrador),
        firmas=firmas or [])
