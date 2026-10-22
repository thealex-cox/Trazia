"""
Fase 1 · Extracción de entidades.

1. Segmenta el texto en enunciados conservando su posición exacta en el
   original (posicion_inicio / posicion_fin), base de la trazabilidad.
2. Marca como RUIDO lo que no puede ser un requisito: comentarios entre
   paréntesis, encabezados sin verbo, pausas de la reunión, frases muy cortas.
3. De cada enunciado candidato extrae actor, acción, objeto y condición.

spaCy aporta la gramática (oraciones, verbos, sujetos, objetos). Como su
modelo pequeño se equivoca a veces, se combina con reglas simples y el
analista valida el resultado en la fase 4.
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache

import spacy

MODELO_SPACY = 'es_core_news_sm'

# Verbos que no expresan la acción del requisito, solo obligación o posibilidad
VERBOS_AUXILIARES = {'tener', 'poder', 'deber', 'querer', 'necesitar', 'ser', 'estar', 'haber', 'ir', 'gustar',
                     'permitir'}

# Palabras que marcan dónde empieza lo que se pide ("el sistema DEBE permitir que...")
MARCAS_OBLIGACION = {'deber', 'tener', 'poder', 'necesitar', 'querer'}

# Nunca son el objeto de un requisito
NO_OBJETOS = {'sistema', 'aplicación', 'plataforma', 'app', 'nosotros', 'nosotras', 'ellos', 'ellas'}

PALABRAS_RUIDO = ('interrupción', 'se retoma', 'receso', 'pausa', 'café', 'almuerzo', 'se corta la llamada',
                  'fin de la reunión', 'inicio de la reunión')

# Sustantivos que designan personas/roles (actores). Además se aceptan las
# terminaciones típicas de roles, salvo las excepciones de la lista negra.
ACTORES_CONOCIDOS = {'paciente', 'médico', 'doctor', 'doctora', 'enfermero', 'enfermera', 'recepcionista',
                     'usuario', 'cliente', 'administrador', 'estudiante', 'docente', 'profesor', 'secretaria',
                     'cajero', 'cajera', 'repartidor', 'vendedor', 'proveedor', 'gerente', 'supervisor',
                     'operador', 'empleado', 'analista', 'auditor', 'invitado', 'mesero', 'conductor',
                     'socio', 'socia', 'instructor', 'instructora', 'entrenador', 'miembro', 'afiliado',
                     'alumno', 'alumna', 'tutor', 'huésped', 'ciudadano', 'comprador', 'jefe', 'coordinador'}
TERMINACIONES_ACTOR = ('ista', 'dor', 'dora', 'ente', 'ante', 'ario', 'aria')
NO_ACTORES = {'servidor', 'computador', 'ordenador', 'navegador', 'indicador', 'contenedor', 'buscador',
              'componente', 'ambiente', 'restaurante', 'expediente', 'accidente', 'incidente', 'calendario',
              'formulario', 'horario', 'inventario', 'comentario', 'diario', 'vocabulario', 'escenario',
              'presupuesto', 'siguiente', 'pendiente', 'importante', 'detalle', 'lista', 'pista', 'vista',
              'revista', 'entrevista', 'conquista', 'propuesta', 'contador', 'marcador', 'monitor'}

PATRON_CONDICION = re.compile(
    r'\b(cuando|si|mientras|en caso de que|siempre que|una vez que|antes de que|después de que)\b[^,.;:]+',
    re.IGNORECASE)


@dataclass
class Enunciado:
    texto: str
    inicio: int               # posición en el texto original
    fin: int
    es_ruido: bool = False
    motivo_ruido: str = ''
    actor: str = ''
    accion: str = ''
    objeto: str = ''
    condicion: str = ''
    verbos_coordinados: list[str] = field(default_factory=list)  # para la regla de multiplicidad


@lru_cache(maxsize=1)
def cargar_modelo():
    """Carga spaCy una sola vez por proceso (tarda ~0.5 s)."""
    return spacy.load(MODELO_SPACY)


# --- Segmentación ---

def _trozos(texto, por_oraciones):
    """
    Divide el texto en (inicio, fin) sin perder posiciones. Los paréntesis se
    separan primero porque spaCy suele cortarlos mal.
    """
    bloques, cursor = [], 0
    for m in re.finditer(r'\([^)]*\)', texto):
        bloques.append((cursor, m.start(), False))
        bloques.append((m.start(), m.end(), True))  # True = comentario entre paréntesis
        cursor = m.end()
    bloques.append((cursor, len(texto), False))

    nlp = cargar_modelo()
    for inicio, fin, es_parentesis in bloques:
        if es_parentesis or not texto[inicio:fin].strip():
            if texto[inicio:fin].strip():
                yield inicio, fin, True
            continue
        if por_oraciones:
            for oracion in nlp(texto[inicio:fin]).sents:
                yield inicio + oracion.start_char, inicio + oracion.end_char, False
        else:  # por párrafos (líneas en blanco)
            for m in re.finditer(r'[^\n]+(?:\n(?!\s*\n)[^\n]+)*', texto[inicio:fin]):
                yield inicio + m.start(), inicio + m.end(), False


def _recortar(texto, inicio, fin):
    """Quita espacios del borde ajustando las posiciones."""
    trozo = texto[inicio:fin]
    izquierda = len(trozo) - len(trozo.lstrip())
    derecha = len(trozo.rstrip())
    return inicio + izquierda, inicio + derecha


def _motivo_ruido(doc, es_parentesis):
    texto = doc.text.lower()
    if es_parentesis:
        return 'Comentario entre paréntesis'
    if any(p in texto for p in PALABRAS_RUIDO):
        return 'Pausa o comentario de la reunión'
    if len([t for t in doc if t.is_alpha]) < 4:
        return 'Fragmento demasiado corto'
    if not any(t.pos_ in ('VERB', 'AUX') for t in doc):
        return 'Sin verbo (encabezado o dato suelto)'
    return ''


# --- Entidades ---

def es_actor(token):
    lema = token.lemma_.lower()
    if token.pos_ not in ('NOUN', 'PROPN') or lema in NO_ACTORES:
        return False
    return lema in ACTORES_CONOCIDOS or lema.endswith(TERMINACIONES_ACTOR)


def _fuera_de(token, rango):
    return not (rango and rango[0] <= token.idx < rango[1])


def _extraer_entidades(doc, enunciado, detectar_actores):
    m = PATRON_CONDICION.search(doc.text)
    rango_condicion = (m.start(), m.end()) if m else None
    enunciado.condicion = m.group(0).strip() if m else ''

    # Acción: verbo "de contenido" (no auxiliar) fuera de la condición. Si el
    # enunciado dice qué se debe/necesita hacer, se toma el primero DESPUÉS de esa
    # marca ("agendamos..., así que el sistema debe permitir que X registre" -> registrar).
    # Si no hay ninguno se deja vacía: mejor un hueco que el analista completa.
    verbos = [t for t in doc if t.pos_ == 'VERB' and t.lemma_.lower() not in VERBOS_AUXILIARES
              and _fuera_de(t, rango_condicion)]
    marca = next((t.i for t in doc if t.lemma_.lower() in MARCAS_OBLIGACION), None)
    if marca is not None:
        verbos = [t for t in verbos if t.i > marca]  # lo anterior a "debe..." es contexto, no lo pedido
    verbo = verbos[0] if verbos else None
    enunciado.accion = verbo.lemma_.lower() if verbo else ''

    # Actor: persona que es sujeto del verbo elegido; si no, cualquier sujeto/núcleo
    # que sea persona fuera de la condición; si no, el Sistema.
    if detectar_actores:
        candidatos = [t for t in doc if t.dep_ in ('nsubj', 'nsubj:pass', 'ROOT') and es_actor(t)
                      and _fuera_de(t, rango_condicion)]
        del_verbo = [t for t in candidatos if verbo is not None and t.head == verbo]
        elegido = (del_verbo or candidatos)[:1]
        enunciado.actor = elegido[0].lemma_.capitalize() if elegido else 'Sistema'

    # Objeto: complemento directo del verbo; si falta, su sujeto (frases como
    # "le llega un correo"); si no, el primer sustantivo que lo sigue.
    def vale(t):
        return t.pos_ in ('NOUN', 'PROPN') and t.lemma_.lower() not in NO_OBJETOS

    objeto = None
    if verbo is not None:
        hijos = list(verbo.children)
        # Una persona sí puede ser el objeto ("gestionar los médicos"), pero no si es el sujeto
        objeto = (next((h for h in hijos if h.dep_ == 'obj' and vale(h)), None)
                  or next((h for h in hijos if h.dep_ in ('nsubj', 'nsubj:pass') and vale(h)
                           and not es_actor(h)), None)
                  or next((t for t in doc[verbo.i - doc[0].i + 1:] if t.pos_ == 'NOUN' and vale(t)), None))
    if objeto is not None:
        palabras = [t for t in objeto.subtree if t.i >= objeto.i and not t.is_punct][:10]
        enunciado.objeto = ' '.join(t.text for t in palabras)[:120]

    # Verbos coordinados con "y"/"e" (posible multiplicidad: dos requisitos en uno)
    enunciado.verbos_coordinados = [
        t.lemma_ for t in doc if t.pos_ == 'VERB' and t.dep_ == 'conj' and t.head.pos_ == 'VERB'
        and any(c.dep_ == 'cc' and c.lower_ in ('y', 'e') for c in t.children)]


def analizar(texto, filtrar_ruido=True, segmentar_oraciones=True, detectar_actores=True):
    """Devuelve la lista de Enunciado del texto, en orden."""
    nlp = cargar_modelo()
    resultado = []
    for inicio, fin, es_parentesis in _trozos(texto, segmentar_oraciones):
        inicio, fin = _recortar(texto, inicio, fin)
        if inicio >= fin:
            continue
        doc = nlp(texto[inicio:fin])
        enunciado = Enunciado(texto=texto[inicio:fin], inicio=inicio, fin=fin)
        motivo = _motivo_ruido(doc, es_parentesis) if filtrar_ruido else ''
        if motivo:
            enunciado.es_ruido, enunciado.motivo_ruido = True, motivo
        else:
            _extraer_entidades(doc, enunciado, detectar_actores)
        resultado.append(enunciado)
    return resultado
