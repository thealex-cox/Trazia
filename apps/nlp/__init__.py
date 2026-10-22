"""
Motor de lenguaje natural del pipeline (lógica pura, sin base de datos).

  analizador.py   Fase 1: segmentación, ruido y entidades (spaCy)
  clasificador.py Fase 2: funcional / no funcional + ISO/IEC 25010 (simulado con reglas)
  defectos.py     Fase 3: defectos de redacción según las reglas léxicas

El orquestador que guarda los resultados está en apps/proyectos/pipeline.py.
"""
