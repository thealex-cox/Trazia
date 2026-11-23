"""
Pruebas de la integración con Claude. La API se simula (mock): no hay
llamadas reales ni costo. Comprueban qué se envía y cómo se usa la respuesta.

Ejecutar:  python manage.py test apps.nlp
"""

import json
import os
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from . import claude
from .ears import DatosRequisito

TAXONOMIA = {
    'Adecuación funcional': ['Completitud funcional', 'Corrección funcional'],
    'Eficiencia de desempeño': ['Comportamiento temporal'],
    'Seguridad': ['Confidencialidad'],
}
PATRONES = {'Ubicuo': 'El <sistema> deberá <respuesta>.',
            'Dirigido por evento': 'Cuando <disparador>, el <sistema> deberá <respuesta>.'}


def respuesta(datos, stop_reason='end_turn'):
    return SimpleNamespace(stop_reason=stop_reason,
                           content=[SimpleNamespace(type='text', text=json.dumps(datos, ensure_ascii=False))])


class ClienteFalso:
    """Imita client.beta.messages.create y guarda cada petición."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.peticiones = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.peticiones.append(kwargs)
        return self.respuestas.pop(0)


@mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'clave-de-prueba'})
class ClaudeTests(SimpleTestCase):

    def usar(self, *respuestas):
        cliente = ClienteFalso(*respuestas)
        parche = mock.patch.object(claude, '_cliente', return_value=cliente)
        parche.start()
        self.addCleanup(parche.stop)
        return cliente

    # --- Fase 2 ---

    def test_clasifica_en_lote_con_esquema_cerrado(self):
        cliente = self.usar(respuesta({'clasificaciones': [
            {'indice': 1, 'tipo': 'no_funcional', 'caracteristica': 'Eficiencia de desempeño',
             'subcaracteristica': 'Comportamiento temporal', 'justificacion': 'Pide rapidez.'},
            {'indice': 0, 'tipo': 'funcional', 'caracteristica': 'Adecuación funcional',
             'subcaracteristica': 'Completitud funcional', 'justificacion': 'Describe una función.'},
        ]}))
        resultado = claude.clasificar_lote(['Sacar cita desde el celular.', 'Que sea rápido.'],
                                           'claude-opus-5-5', TAXONOMIA)
        self.assertEqual([(c.tipo, c.subcaracteristica) for c in resultado],
                         [('funcional', 'Completitud funcional'), ('no_funcional', 'Comportamiento temporal')])

        peticion = cliente.peticiones[0]
        self.assertEqual(len(cliente.peticiones), 1)                       # una sola llamada para el lote
        self.assertEqual(peticion['model'], 'claude-opus-5-5')
        self.assertEqual((peticion['fallbacks'], peticion['betas']), ('default', [claude.BETA_FALLBACK]))
        item = peticion['output_config']['format']['schema']['properties']['clasificaciones']['items']
        self.assertEqual(item['properties']['subcaracteristica']['enum'],
                         ['Completitud funcional', 'Comportamiento temporal', 'Confidencialidad', 'Corrección funcional'])
        self.assertIn('[1] Que sea rápido.', peticion['messages'][0]['content'])

    def test_corrige_caracteristica_que_no_corresponde_a_la_sub(self):
        self.usar(respuesta({'clasificaciones': [
            {'indice': 0, 'tipo': 'no_funcional', 'caracteristica': 'Eficiencia de desempeño',
             'subcaracteristica': 'Confidencialidad', 'justificacion': 'Datos delicados.'}]}))
        c = claude.clasificar_lote(['Los datos son delicados.'], 'claude-opus-5-5', TAXONOMIA)[0]
        self.assertEqual(c.caracteristica, 'Seguridad')

    def test_falta_un_indice(self):
        self.usar(respuesta({'clasificaciones': []}))
        with self.assertRaisesMessage(claude.ErrorClaude, 'no devolvió clasificación para 1'):
            claude.clasificar_lote(['Texto.'], 'claude-opus-5-5', TAXONOMIA)

    # --- Fase 4 ---

    def test_propone_ears_respetando_el_patron_obligatorio(self):
        cliente = self.usar(respuesta({'propuestas': [
            {'indice': 0, 'patron': 'Ubicuo',
             'texto': 'Cuando el paciente confirme,  el sistema deberá registrar la cita.'}]}))
        datos = DatosRequisito('funcional', '', 'Paciente', 'sacar', 'cita', '',
                               texto_origen='los pacientes puedan sacar su cita')
        propuesta = claude.proponer_lote([(datos, 'Dirigido por evento')], 'claude-opus-5-5', PATRONES)[0]
        self.assertEqual(propuesta.patron, 'Dirigido por evento')
        self.assertEqual(propuesta.texto, 'Cuando el paciente confirme, el sistema deberá registrar la cita.')
        contenido = cliente.peticiones[0]['messages'][0]['content']
        self.assertIn('«los pacientes puedan sacar su cita»', contenido)
        self.assertIn('Patrón obligatorio: Dirigido por evento', contenido)
        self.assertNotIn('Defectos detectados', contenido)  # sin defectos, no se agrega la línea

    def test_envia_los_defectos_de_las_reglas_para_que_los_corrija(self):
        cliente = self.usar(respuesta({'propuestas': [
            {'indice': 0, 'patron': 'Ubicuo', 'texto': 'El sistema deberá mostrar la agenda en [N] segundos.'}]}))
        datos = DatosRequisito('no_funcional', 'Comportamiento temporal', '', 'mostrar', 'agenda', '',
                               texto_origen='que la agenda cargue rápido',
                               defectos=(('Ambigüedad', 'rápido', 'Solicitar métrica cuantificable'),))
        claude.proponer_lote([(datos, None)], 'claude-opus-5-5', PATRONES)
        peticion = cliente.peticiones[0]
        self.assertIn('Defectos detectados: «rápido» (Ambigüedad: Solicitar métrica cuantificable)',
                      peticion['messages'][0]['content'])
        self.assertNotIn('Defectos detectados:', peticion['system'])  # van en el mensaje: el sistema se sigue cacheando

    # --- Errores ---

    def test_rechazo_de_seguridad(self):
        self.usar(respuesta({}, stop_reason='refusal'))
        with self.assertRaisesMessage(claude.ErrorClaude, 'rechazo de seguridad'):
            claude.clasificar_lote(['Texto.'], 'claude-opus-5-5', TAXONOMIA)

    def test_respuesta_cortada(self):
        self.usar(respuesta({}, stop_reason='max_tokens'))
        with self.assertRaisesMessage(claude.ErrorClaude, 'incompleta'):
            claude.proponer_lote([(DatosRequisito('funcional', '', '', '', '', ''), None)], 'x', PATRONES)

    def test_sin_clave_no_llama_a_la_api(self):
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': ''}), mock.patch.object(claude, '_cliente') as cliente:
            with self.assertRaisesMessage(claude.ErrorClaude, 'ANTHROPIC_API_KEY'):
                claude.clasificar_lote(['Texto.'], 'claude-opus-5-5', TAXONOMIA)
            cliente.assert_not_called()

    # --- Criterios de aceptación ---

    def test_propone_criterios_sin_repetir_los_existentes(self):
        cliente = self.usar(respuesta({'criterios': [
            {'dado': 'el paciente inició sesión', 'cuando': 'confirma la cita', 'entonces': 'la cita queda registrada.'},
            {'dado': 'el horario ya está ocupado', 'cuando': 'intenta reservarlo', 'entonces': 've [mensaje de error]'},
        ]}))
        datos = DatosRequisito('funcional', 'Completitud funcional', 'Paciente', 'reservar', 'cita', '',
                               texto_origen='Que el paciente saque la cita desde el celular.')
        criterios = claude.proponer_criterios('El sistema deberá permitir al paciente reservar la cita.', datos,
                                              [('a', 'b', 'c')], 'claude-opus-5-5')
        self.assertEqual([(c.cuando, c.entonces) for c in criterios],
                         [('confirma la cita', 'la cita queda registrada'), ('intenta reservarlo', 've [mensaje de error]')])
        contenido = cliente.peticiones[0]['messages'][0]['content']
        self.assertIn('reservar la cita', contenido)
        self.assertIn('Dado a, cuando b, entonces c', contenido)  # se le pasan los que ya existen

    def test_propone_modulo_y_reutiliza_el_existente(self):
        cliente = self.usar(respuesta({
            'modulo': 'gestión de citas', 'prioridad': 'must', 'justificacion': 'El interesado dijo «tiene que».',
            'razon': 'El paciente  necesita agendar sin llamar.',
            'riesgo': {'valor': 'alto', 'motivo': 'Sin reservas no hay atención.'},
            'dificultad': {'valor': 'media', 'motivo': 'Requiere agenda en línea.'},
            'dependencias': {'valor': ['rf-001', 'RF-777', 'RF-001'], 'motivo': 'Necesita el registro.'}}))
        datos = DatosRequisito('funcional', 'Completitud funcional', 'Paciente', 'reservar', 'cita', '',
                               texto_origen='El paciente tiene que poder sacar la cita.')
        resultado = claude.proponer_organizacion(
            'El sistema deberá permitir al paciente reservar la cita.', datos, ['Gestión de citas', 'Pagos'],
            'claude-opus-5-5', otros_requisitos=[('RF-001', 'El sistema deberá registrar al paciente.')])
        self.assertEqual((resultado['modulo'], resultado['prioridad']), ('Gestión de citas', 'must'))  # el existente
        self.assertEqual(resultado['razon'], 'El paciente necesita agendar sin llamar.')
        self.assertEqual((resultado['riesgo'], resultado['dificultad']), ('alto', 'media'))
        self.assertEqual(resultado['dependencias'], ['RF-001'])  # sin el inventado ni repetidos
        contenido = cliente.peticiones[0]['messages'][0]['content']
        self.assertIn('Gestión de citas, Pagos', contenido)
        self.assertIn('- RF-001: El sistema deberá registrar al paciente.', contenido)

    def test_propone_valores_para_los_marcadores(self):
        cliente = self.usar(respuesta({'valores': [
            {'indice': 1, 'valor': '95', 'motivo': 'Percentil habitual.'},
            {'indice': 0, 'valor': '2', 'motivo': 'Práctica común en apps web.'},
        ]}))
        datos = DatosRequisito('no_funcional', 'Comportamiento temporal', '', '', '', '',
                               texto_origen='Que la app sea rápida.')
        valores = claude.proponer_valores('El sistema deberá responder en [N] segundos para el [P] %.', datos,
                                          [('Enunciado', '[N]', 'x'), ('Enunciado', '[P]', 'x')], 'claude-opus-5-5')
        self.assertEqual(valores, [('2', 'Práctica común en apps web.'), ('95', 'Percentil habitual.')])
        self.assertIn('[1] [P] en Enunciado', cliente.peticiones[0]['messages'][0]['content'])
