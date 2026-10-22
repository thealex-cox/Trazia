# Trazia – Prototipo de diseño (Avance 1)

Plataforma web para la transformación de lenguaje natural en especificaciones de requisitos de software basada en ISO/IEC/IEEE 29148:2018.

> Avance 1: estructura base Django + PostgreSQL y diseño de pantallas con **datos de demostración** (`apps/core/datos_demo.py`). Sin lógica de negocio.

## Ejecutar

```powershell
.\venv\Scripts\activate
python manage.py migrate
python manage.py cargar_catalogos      # fases, EARS, ISO 25010, reglas léxicas...
python manage.py crear_usuarios_demo
python manage.py runserver 127.0.0.1:8080
```

Configuración de la base de datos en `.env` (copiar de `.env.example`).

Pruebas automáticas (crean una BD temporal y la borran al terminar):

```powershell
python manage.py test apps
```

## Cuentas y roles

Los roles son grupos de Django. Para crear (o restablecer) los grupos y las cuentas de demostración:

```powershell
python manage.py crear_usuarios_demo
```

| Rol | Usuario | Contraseña |
|---|---|---|
| Administrador (también entra a `/admin/`) | `admin` | `Admin2026!` |
| Analista de requisitos | `analista` | `Analista2026!` |
| Revisor / Interesado | `revisor` | `Revisor2026!` |

Se puede iniciar sesión con el usuario o con el correo. Con `DEBUG=True` el login muestra botones para entrar directamente con cada cuenta.

La matriz de acceso por módulo está en `apps/cuentas/roles.py` (`ACCESOS`). La usan el decorador `@acceso(...)` de las vistas, el menú lateral y la pantalla "Usuarios y roles".

## Módulos (apps)

| App | Pantallas |
|---|---|
| `core` | Panel de métricas, datos de demo |
| `cuentas` | Login, usuarios y roles, perfil |
| `proyectos` | Lista, detalle, ingesta de texto, pipeline de 6 fases |
| `requisitos` | Lista, editor EARS (human-in-the-loop), matriz de trazabilidad |
| `revision` | Bandeja del revisor (observar / aprobar) |
| `documentos` | Vista previa y exportación del SRS |
| `catalogos` | Plantillas EARS, taxonomía ISO/IEC 25010, reglas léxicas |

## Pipeline NLP

| Fase | Dónde | Qué hace |
|---|---|---|
| 1 | `apps/nlp/analizador.py` | Segmenta con spaCy, descarta ruido y extrae actor, acción, objeto y condición |
| 2 | `apps/nlp/clasificador.py` | Funcional / no funcional + ISO/IEC 25010 (modelo **simulado** con palabras clave) |
| 3 | `apps/nlp/defectos.py` | Aplica las reglas léxicas activas del catálogo |
| 4 | `apps/nlp/ears.py` + `apps/requisitos/normalizacion.py` | Sugerencia EARS; el analista acepta, edita, regenera o rechaza |
| 5 | `apps/nlp/organizacion.py` + `apps/requisitos/organizacion.py` | Módulos, MoSCoW y criterios Given-When-Then (solo completa lo vacío) |
| 6 | `apps/documentos/srs.py` + `exportar.py` + `versiones.py` | SRS por versiones con DOCX y PDF |

`apps/proyectos/pipeline.py` orquesta las fases 1–4 y guarda cada resultado intermedio.
El flujo de revisión (enviar → observar/aprobar) está en `apps/revision/flujo.py`.
