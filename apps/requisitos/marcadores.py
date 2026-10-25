"""
«Proponer valores»: la IA sugiere un valor para cada [marcador] del enunciado
y de los criterios de aceptación. Nada se guarda solo: el analista acepta o
cambia cada valor y recién entonces se reemplazan los marcadores.

Cada marcador se identifica por dónde está (enunciado o campo de un criterio)
y por su posición en ese texto, así un mismo «[N]» repetido se trata por separado.
"""

import re

from django.db import transaction

from apps.core.actividad import registrar
from apps.nlp import proveedores

MARCADOR = re.compile(r'\[[^\]]+\]')
CAMPOS = (('dado', 'Dado'), ('cuando', 'Cuando'), ('entonces', 'Entonces'))


class TextoCambiado(Exception):
    pass


ENUNCIADO, CRITERIOS = 'enunciado', 'criterios'


def _textos(requisito, ambito=None):
    """[(clave, etiqueta, texto)] de los lugares donde puede haber marcadores (todos o de un ámbito)."""
    lugares = []
    if ambito in (None, ENUNCIADO):
        lugares.append(('enunciado', 'Enunciado', requisito.enunciado_final))
    if ambito in (None, CRITERIOS):
        for n, c in enumerate(requisito.criterios.all(), start=1):
            lugares += [(f'criterio:{c.pk}:{campo}', f'Criterio {n} · {nombre}', getattr(c, campo))
                        for campo, nombre in CAMPOS]
    return lugares


def _buscar(lugares):
    items = []
    for clave, etiqueta, texto in lugares:
        for posicion, m in enumerate(MARCADOR.finditer(texto or '')):
            items.append({'clave': clave, 'posicion': posicion, 'etiqueta': etiqueta,
                          'marcador': m.group(0), 'texto': texto})
    return items


def pendientes(requisito, ambito=None):
    """Lista de marcadores sin completar, en orden de aparición."""
    return _buscar(_textos(requisito, ambito))


def _pedir_valores(requisito, items, modelo_lenguaje):
    from .normalizacion import _datos
    propuestas = proveedores.proponer_valores(
        requisito.enunciado_final, _datos(requisito),
        [(i['etiqueta'], i['marcador'], i['texto']) for i in items], modelo_lenguaje,
        sistema=f'{requisito.proyecto.nombre} (cliente: {requisito.proyecto.cliente})')
    for item, (valor, motivo) in zip(items, propuestas):
        item.update(valor=valor, motivo=motivo)
    return items


def proponer(requisito, modelo_lenguaje, ambito=None):
    """Agrega a cada marcador pendiente un valor propuesto y su motivo."""
    items = pendientes(requisito, ambito)
    return _pedir_valores(requisito, items, modelo_lenguaje) if items else []


def completar_sugeridos(requisito, lista, modelo_lenguaje):
    """
    Criterios sugeridos que aún no se agregaron: reemplaza sus marcadores por los
    valores propuestos (siguen siendo editables antes de «Agregar este criterio»).
    Devuelve (lista nueva, {índice: [notas]}, cuántos se completaron).
    """
    lugares = [(f'{i}:{campo}', f'Sugerido {i + 1} · {nombre}', c[campo])
               for i, c in enumerate(lista) if c for campo, nombre in CAMPOS]
    items = _buscar(lugares)
    if not items:
        return lista, {}, 0
    _pedir_valores(requisito, items, modelo_lenguaje)
    por_lugar, notas = {}, {}
    for item in items:
        if item['valor']:
            por_lugar.setdefault(item['clave'], {})[item['posicion']] = item['valor']
            indice = int(item['clave'].split(':')[0])
            notas.setdefault(indice, []).append(f"{item['marcador']} → {item['valor']}: {item['motivo']}")
    nueva = [dict(c) if c else None for c in lista]
    for clave, valores in por_lugar.items():
        i, campo = clave.split(':')
        nueva[int(i)][campo] = _reemplazar(nueva[int(i)][campo], valores)
    return nueva, notas, sum(len(v) for v in por_lugar.values())


def _reemplazar(texto, valores):
    """Reemplaza el marcador n.º i por valores[i] (si el valor está vacío, el marcador queda)."""
    contador = iter(range(len(MARCADOR.findall(texto))))
    return MARCADOR.sub(lambda m: valores.get(next(contador)) or m.group(0), texto)


@transaction.atomic
def aplicar(requisito, usuario, items, valores, modelo):
    """
    `items` son los marcadores propuestos (guardados en la sesión) y `valores`
    lo que confirmó el analista, en el mismo orden. Devuelve cuántos se completaron.
    """
    from .normalizacion import _resolver_defectos
    actuales = {clave: texto for clave, _, texto in _textos(requisito)}
    por_lugar, aceptados, cambiados = {}, 0, 0
    for item, valor in zip(items, valores):
        if actuales.get(item['clave']) != item['texto']:
            raise TextoCambiado('El texto cambió desde que se propusieron los valores. Vuelve a pulsar «Proponer valores».')
        valor = ' '.join(valor.split())
        if not valor:
            continue
        por_lugar.setdefault(item['clave'], {})[item['posicion']] = valor
        if valor == item.get('valor'):
            aceptados += 1
        else:
            cambiados += 1

    criterios = {str(c.pk): c for c in requisito.criterios.all()}
    for clave, valores_lugar in por_lugar.items():
        nuevo = _reemplazar(actuales[clave], valores_lugar)
        if clave == 'enunciado':
            requisito.enunciado_final = nuevo
            requisito.save(update_fields=['enunciado_final', 'actualizado_en'])
            _resolver_defectos(requisito)
        else:
            _, pk, campo = clave.split(':')
            setattr(criterios[pk], campo, nuevo)
            criterios[pk].save(update_fields=[campo])

    total = aceptados + cambiados
    if total:
        partes = []
        if aceptados:
            partes.append(f'{aceptados} propuesto{"s" if aceptados > 1 else ""} por {modelo} y aceptado{"s" if aceptados > 1 else ""}')
        if cambiados:
            partes.append(f'{cambiados} escrito{"s" if cambiados > 1 else ""} por el analista')
        registrar(usuario, requisito.proyecto, 'completar_marcadores',
                  f'Completó {total} marcador{"es" if total > 1 else ""} de {requisito.codigo} ({", ".join(partes)})',
                  requisito)
    return total
