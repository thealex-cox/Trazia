"""
Pruebas del motor de lenguaje (sin base de datos).

Ejecutar:  python manage.py test apps.nlp
"""

from django.test import SimpleTestCase

from . import analizador, clasificador, defectos

TEXTO = (
    "Reunión con la Dra. León – 28/09/2026.\n"
    "Bueno, la idea es que los pacientes puedan sacar su cita desde el celular sin tener que llamar. "
    "Que el sistema sea rápido, que no se demore mucho al cargar los horarios. "
    "Cuando el paciente agende, le debería llegar un correo con la confirmación. "
    "El médico tiene que poder ver su agenda del día y las citas de la semana. "
    "(Interrupción: café, se retoma a los 5 minutos.) "
    "Los datos de los pacientes son delicados, tienen que estar protegidos adecuadamente."
)


class AnalizadorTests(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enunciados = analizador.analizar(TEXTO)
        cls.candidatos = [e for e in cls.enunciados if not e.es_ruido]

    def test_posiciones_coinciden_con_el_texto_original(self):
        for e in self.enunciados:
            self.assertEqual(TEXTO[e.inicio:e.fin], e.texto)

    def test_descarta_encabezado_y_parentesis_como_ruido(self):
        ruido = [e.texto for e in self.enunciados if e.es_ruido]
        self.assertEqual(len(ruido), 2)
        self.assertTrue(ruido[0].startswith('Reunión con'))
        self.assertTrue(ruido[1].startswith('(Interrupción'))
        self.assertEqual(len(self.candidatos), 5)

    def test_extrae_actor_accion_objeto(self):
        primero = self.candidatos[0]
        self.assertEqual((primero.actor, primero.accion), ('Paciente', 'sacar'))
        self.assertIn('cita', primero.objeto)
        medico = self.candidatos[3]
        self.assertEqual((medico.actor, medico.accion), ('Médico', 'ver'))

    def test_condicion_y_actor_por_defecto(self):
        correo = self.candidatos[2]
        self.assertEqual(correo.condicion, 'Cuando el paciente agende')
        self.assertEqual(correo.actor, 'Sistema')  # el paciente está en la condición, no es quien actúa

    def test_opciones_desactivadas(self):
        sin_filtro = analizador.analizar(TEXTO, filtrar_ruido=False, detectar_actores=False)
        self.assertFalse(any(e.es_ruido for e in sin_filtro))
        self.assertTrue(all(e.actor == '' for e in sin_filtro))
        por_parrafos = analizador.analizar('Primera línea con un verbo que sirve.\n\nSegunda línea que también sirve.',
                                           segmentar_oraciones=False)
        self.assertEqual(len(por_parrafos), 2)


class ClasificadorTests(SimpleTestCase):

    def test_funcional_por_defecto(self):
        c = clasificador.clasificar('El médico tiene que poder ver su agenda del día.')
        self.assertEqual((c.tipo, c.caracteristica), (clasificador.FUNCIONAL, 'Adecuación funcional'))

    def test_no_funcionales(self):
        casos = {
            'Que el sistema sea rápido al cargar los horarios.': 'Comportamiento temporal',
            'Los datos deben estar protegidos.': 'Confidencialidad',
            'La aplicación debe ser fácil de usar.': 'Operabilidad',
            'El sistema debe estar disponible 24/7.': 'Disponibilidad',
        }
        for texto, sub in casos.items():
            with self.subTest(texto=texto):
                c = clasificador.clasificar(texto)
                self.assertEqual((c.tipo, c.subcaracteristica), (clasificador.NO_FUNCIONAL, sub))


class DefectosTests(SimpleTestCase):
    REGLAS = [
        defectos.Regla('RL-01', 'Ambigüedad', 'rápido, fácil', 'Solicitar métrica'),
        defectos.Regla('RL-02', 'No verificable', 'mucho, poco', 'Solicitar umbral'),
        defectos.Regla('RL-03', 'Incompletitud', 'etc., y/o', 'Enumerar'),
        defectos.Regla('RL-04', 'Multiplicidad', 'verbos coordinados', 'Dividir'),
    ]

    def test_detecta_terminos_con_variaciones(self):
        hallazgos = defectos.detectar('Debe ser rápida y no tardar muchos segundos, etc.', [], self.REGLAS)
        self.assertEqual({(h.regla.codigo, h.termino) for h in hallazgos},
                         {('RL-02', 'muchos'), ('RL-03', 'etc.')})  # "rápida" no es "rápido…"

    def test_no_confunde_palabras_parecidas(self):
        self.assertEqual(defectos.detectar('Registrar el pocotón con rapidez', [], self.REGLAS[:2]), [])

    def test_multiplicidad_usa_verbos_coordinados(self):
        hallazgos = defectos.detectar('Registrar y enviar la cita', ['registrar', 'enviar'], self.REGLAS)
        self.assertEqual([h.regla.codigo for h in hallazgos], ['RL-04'])
        self.assertEqual(hallazgos[0].severidad, 'baja')
