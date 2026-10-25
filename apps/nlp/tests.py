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


class OrganizacionTests(SimpleTestCase):
    """Fase 5: módulos, MoSCoW y Given-When-Then."""

    def test_modulos_por_tema_y_por_objeto(self):
        from .organizacion import modulo_para
        self.assertEqual(modulo_para('funcional', '', 'enviar', 'correo', ''), 'Notificaciones')
        self.assertEqual(modulo_para('funcional', '', 'consultar', 'reportes de citas', ''), 'Reportes')
        self.assertEqual(modulo_para('funcional', '', 'registrar', 'cita', ''), 'Gestión de citas')
        self.assertEqual(modulo_para('funcional', '', 'emitir', 'ración', ''), 'Gestión de raciones')
        self.assertEqual(modulo_para('no_funcional', 'Seguridad', '', '', ''), 'Seguridad')

    def test_moscow_segun_la_expresion_del_interesado(self):
        from .organizacion import prioridad_para
        casos = {
            'El médico tiene que poder ver su agenda.': 'must',
            'Le debería llegar un correo.': 'should',
            'Sería bueno ver reportes.': 'could',
            'Los pagos en línea no por ahora, más adelante.': 'wont',
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(prioridad_para(texto, 'funcional').valor, esperado)
        self.assertEqual(prioridad_para('Que cargue los horarios.', 'no_funcional').valor, 'should')

    def test_criterio_con_actor_y_con_condicion(self):
        from .organizacion import criterio_para
        c = criterio_para('funcional', '', 'Paciente', 'sacar', 'cita', '',
                          'El sistema deberá permitir al paciente registrar la cita.')
        self.assertEqual((c.dado, c.cuando), ('el paciente ha iniciado sesión en el sistema',
                                              'el paciente solicita registrar la cita'))
        c = criterio_para('funcional', '', 'Sistema', 'llegar', 'correo', 'Cuando el paciente agende',
                          'Cuando el paciente agende, el sistema deberá enviar el correo.')
        self.assertEqual((c.cuando, c.entonces), ('el paciente agende', 'el sistema debe enviar el correo'))


    def test_criterio_no_funcional_no_repite_marcadores(self):
        from .organizacion import criterio_para
        c = criterio_para('no_funcional', 'Accesibilidad', 'Sistema', '', '', '',
                          'El sistema deberá permitir completar [tarea] en un máximo de [M] pasos.')
        self.assertNotIn('[', c.dado + c.cuando + c.entonces)    # los marcadores se completan solo en el enunciado
        self.assertIn('prueba de usabilidad', c.cuando)
        self.assertEqual(c.entonces, 'los resultados de la prueba cumplen los valores exigidos en el enunciado del requisito')

    def test_criterio_no_funcional_concreto_cita_el_enunciado(self):
        from .organizacion import criterio_para
        c = criterio_para('no_funcional', 'Comportamiento temporal', 'Sistema', '', '', '',
                          'El sistema deberá mostrar los horarios en 2 segundos o menos.')
        self.assertEqual(c.entonces, 'se comprueba que el sistema logra mostrar los horarios en 2 segundos o menos')
        c = criterio_para('no_funcional', 'Confidencialidad', 'Sistema', '', '', '',
                          'El sistema deberá cifrar los datos de pago.')
        self.assertEqual(c.entonces, 'el sistema rechaza la operación y registra el intento')


class CasosGimnasioTests(SimpleTestCase):
    """Casos del ejemplo del gimnasio (guía de uso)."""

    def test_reconoce_socio_e_instructor_como_actores(self):
        socio = [e for e in analizador.analizar('Los socios puedan reservar clases desde la app.') if not e.es_ruido][0]
        self.assertEqual(socio.actor, 'Socio')
        instructor = [e for e in analizador.analizar('El instructor tiene que poder ver la lista de inscritos.')
                      if not e.es_ruido][0]
        self.assertEqual(instructor.actor, 'Instructor')

    def test_articulo_de_plurales_femeninos(self):
        from .ears import con_articulo
        self.assertEqual([con_articulo(x) for x in ('clases', 'reservaciones', 'horarios', 'reportes')],
                         ['las clases', 'las reservaciones', 'los horarios', 'los reportes'])


class CasosEntrevistaTests(SimpleTestCase):
    """Casos encontrados con la entrevista de la recepcionista (Parte 9)."""

    def unico(self, texto):
        candidatos = [e for e in analizador.analizar(texto) if not e.es_ruido]
        self.assertEqual(len(candidatos), 1)
        return candidatos[0]

    def test_una_persona_puede_ser_el_objeto(self):
        e = self.unico('El administrador necesita gestionar los médicos y sus horarios de atención.')
        self.assertEqual((e.actor, e.accion), ('Administrador', 'gestionar'))
        self.assertTrue(e.objeto.startswith('médicos'))

    def test_el_sistema_nunca_es_el_objeto(self):
        e = self.unico('Cuando se cancele una cita, el sistema tiene que liberar el horario para otro paciente.')
        self.assertEqual((e.accion, e.objeto.split()[0]), ('liberar', 'horario'))

    def test_lo_anterior_a_debe_es_contexto(self):
        # spaCy no reconoce "registre" como verbo: mejor dejar la acción vacía que tomar "agendar"
        e = self.unico('Nosotras agendamos a los que llaman, así que el sistema debe permitir que la '
                       'recepcionista registre citas.')
        self.assertNotEqual(e.accion, 'agendar')

    def test_ears_respeta_que_el_sistema_es_el_sujeto(self):
        from .ears import DatosRequisito, proponer
        datos = DatosRequisito('funcional', '', 'Sistema', 'liberar', 'horario', 'Cuando se cancele una cita')
        self.assertIn('permitir al usuario', proponer(datos).texto)
        datos.sistema_es_sujeto = True
        self.assertEqual(proponer(datos).texto, 'Cuando se cancele una cita, el sistema deberá liberar el horario.')
