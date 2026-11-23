# Trazia

Plataforma web que transforma textos en lenguaje natural (minutas, entrevistas, notas) en una
especificación de requisitos de software (SRS) conforme a ISO/IEC/IEEE 29148:2018, con
validación humana en cada paso.

**Stack:** Django 5.2 · PostgreSQL · spaCy 3.8 (`es_core_news_sm`) · Claude API (`anthropic`) · python-docx · reportlab · Bootstrap 5 · Chart.js

## Instalación

```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt          # incluye el modelo de español de spaCy
copy .env.example .env                    # y completar los datos de PostgreSQL
python manage.py migrate
python manage.py cargar_catalogos         # fases, EARS, ISO 25010, reglas léxicas, plantillas SRS
python manage.py crear_usuarios_demo      # grupos de roles y una cuenta por rol
python manage.py cargar_demo              # (opcional) proyecto de ejemplo completo
python manage.py runserver 127.0.0.1:8080
```

`cargar_demo` recorre el flujo completo con dos textos de una clínica: 12 requisitos (10 aprobados,
1 observado, 1 en revisión) y la versión 1.0 del SRS. Lo revisan tres revisores con funciones distintas
(Negocio, Técnica y Calidad); el requisito en revisión ya tiene dos de las tres aprobaciones. Con `--reiniciar`
lo borra y lo vuelve a crear.

Pruebas automáticas (crean una BD temporal y la borran al terminar):

```powershell
python manage.py test apps
```

## Cuentas y roles

| Rol | Usuario | Contraseña | Qué hace |
|---|---|---|---|
| Administrador (también `/admin/`) | `admin` | `Admin2026!` | Usuarios, catálogos; crea los proyectos; ve todos los proyectos |
| Analista de requisitos | `analista` | `Analista2026!` | Carga textos, ejecuta el pipeline, valida, genera el SRS |
| Revisor / Interesado | `revisor` | `Revisor2026!` | Aprueba u observa requisitos y aprueba el SRS final |
| Revisor (función Técnica) | `revisor_tecnico` | `Revisor2026!` | Igual que el revisor, desde la función Técnica |
| Revisor (función Calidad) | `revisor_qa` | `Revisor2026!` | Igual que el revisor, desde la función Calidad (QA) |

La matriz de acceso está en `apps/cuentas/roles.py` (`ACCESOS`). Además, cada usuario solo ve los
proyectos de los que es miembro (`apps/proyectos/permisos.py`); el administrador ve todos.

### Equipo de analistas

Un proyecto puede tener varios analistas:

| | Analista líder (uno por proyecto) | Analista por módulo |
|---|---|---|
| Gestiona el equipo y los datos del proyecto | ✔ | — |
| Organiza los requisitos (fase 5) | ✔ | — |
| Genera el SRS y edita el glosario | ✔ | — |
| Carga textos y ejecuta el pipeline | ✔ | ✔ |
| Valida, edita y envía requisitos | Todos | Los de sus módulos (y los que aún no tienen módulo) |

- Solo el Administrador crea proyectos; al crearlo elige al analista líder. El liderazgo se pasa desde **Equipo → ⋯ → Hacer líder**.
- Los módulos se asignan en **Equipo → ⋯ → Asignar módulos**. Un analista sin módulos trabaja en todos.
- Al líder no se le puede quitar del equipo sin pasar antes el liderazgo a otro analista.
- La lógica está en `apps/proyectos/permisos.py` (`es_lider`, `puede_editar_requisito`).

### Revisión por funciones

Cada revisor del proyecto tiene una **función** (catálogo **Funciones de revisión**). Cada función tiene un alcance
y su propia lista de verificación, basada en las características de un buen requisito de ISO/IEC/IEEE 29148:

| Función | Revisa | Verifica que el requisito sea… |
|---|---|---|
| Negocio | Todos | Necesario, dentro del alcance, con la prioridad correcta |
| Técnica | Todos | Factible, consistente, libre de implementación |
| Calidad (QA) | Todos | No ambiguo, singular, verificable, completo |
| Seguridad | No funcionales de seguridad | Qué se protege, quién accede, normativa |

- Un requisito queda **aprobado** cuando aprueba cada función que le corresponde y tiene revisor en el proyecto
  (basta uno por función). Para aprobar hay que confirmar todos los puntos de la lista.
- Si **cualquier** función lo observa, vuelve al analista. Al reenviarlo empieza una **ronda** nueva y las
  aprobaciones anteriores dejan de contar, porque el requisito pudo cambiar.
- Un revisor sin función es **General**: revisa todo sin lista de verificación, como antes. Si ninguna función
  del equipo cubre un requisito, cualquier revisor puede aprobarlo.
- La lógica está en `apps/revision/flujo.py` (`estado_revision`, `aprobar`, `observar`).

## Documento SRS y firmas

El SRS sigue el esquema de contenido de **ISO/IEC/IEEE 29148:2018, cláusula 9.6** (`apps/documentos/srs.py`):

- **Preliminares:** portada (proyecto, cliente, código, versión, estado), control de versiones, bloque de firmas e índice.
- **1. Introducción:** propósito, alcance, visión general (perspectiva, funciones, usuarios, limitaciones) y definiciones.
- **2. Referencias:** normas y documentos fuente del proyecto.
- **3. Requisitos específicos:** interfaces externas, funciones (por módulo), usabilidad, rendimiento, base de datos
  lógica, restricciones de diseño, atributos del sistema e información de soporte. Cada no funcional va al apartado
  de su característica de ISO/IEC 25010.
- **4. Verificación:** método (inspección, análisis, demostración o prueba) y criterio de aceptación de cada requisito.
- **5. Apéndices:** supuestos y dependencias, acrónimos y matriz de trazabilidad.

**Firmas** (`apps/documentos/firmas.py`), solo en versiones definitivas y en este orden:

1. **Elaboró:** el analista líder.
2. **Revisó:** una firma por cada función de revisión del equipo.
3. **Aprobó:** el revisor de la función marcada como «Aprueba el SRS» (Negocio). Esta firma aprueba la versión.

- **Firma electrónica en Trazia:** se confirma con la contraseña. Queda la huella SHA-256 del PDF, la fecha, la
  hora y la IP. Con la última firma se genera el **PDF firmado**, con el bloque de firmas completo, la huella y un
  **código QR** que abre la página pública `/documentos/verificar/<código>/`. En esa página cualquiera ve las firmas
  y puede subir un PDF para comprobar que no fue alterado.
- **Firma digital con certificado `.p12`** (opcional, `apps/documentos/certificado.py`): quien firmó
  electrónicamente puede firmar también el PDF firmado con su certificado (por ejemplo, el de FirmaEC). Es una
  firma PAdES incremental (pyHanko) y el certificado no se guarda.

## Flujo de trabajo

1. **Proyecto:** el analista lo crea con su fecha de inicio (y, si la conoce, la de fin estimada) y arma el equipo:
   uno o más analistas y revisores con su función.
2. **Ingesta:** pega texto o sube `.txt`/`.md` (español, máx. 5 MB).
3. **Pipeline (fases 1–4):** segmenta y limpia el texto, extrae entidades, clasifica, detecta defectos y propone EARS.
4. **Validación (human-in-the-loop):** el analista acepta, edita, regenera o rechaza cada sugerencia y completa los `[marcadores]`.
5. **Organización (fase 5):** módulos, prioridad MoSCoW y criterios Given-When-Then.
6. **Revisión:** el analista envía; cada función aprueba (con su lista de verificación) u observa; el analista
   corrige y reenvía. El requisito se aprueba cuando aprueban todas las funciones.
7. **SRS (fase 6):** versiones 1.0, 1.1… con DOCX y PDF; borrador si hay requisitos sin aprobar. La versión
   definitiva se firma: elaboró, revisó y aprobó.

## Pipeline NLP

| Fase | Dónde | Qué hace |
|---|---|---|
| 1 | `apps/nlp/analizador.py` | Segmenta con spaCy, descarta ruido y extrae actor, acción, objeto y condición |
| 2 | `apps/nlp/clasificador.py` | Funcional / no funcional + ISO/IEC 25010 (modelo **simulado** con palabras clave) |
| 3 | `apps/nlp/defectos.py` | Aplica las reglas léxicas activas del catálogo |
| 4 | `apps/nlp/ears.py` + `apps/requisitos/normalizacion.py` | Sugerencia EARS; el analista acepta, edita, regenera o rechaza |
| 5 | `apps/nlp/organizacion.py` + `apps/requisitos/organizacion.py` | Módulos, MoSCoW y criterios Given-When-Then (solo completa lo vacío) |
| 6 | `apps/documentos/srs.py` + `exportar.py` + `versiones.py` | SRS por versiones con DOCX y PDF |

- `apps/nlp/` es lógica pura (sin base de datos) y se prueba por separado.
- `apps/proyectos/pipeline.py` orquesta las fases 1–4 y guarda cada resultado intermedio; si una fase falla, deshace los cambios y registra la ejecución como fallida.
- Las fases 2 y 4 pueden usar **Claude** (`apps/nlp/claude.py`, modelo `claude-opus-5-5`) o el modelo
  **simulado** por reglas; se elige en la pantalla del pipeline. `apps/nlp/proveedores.py` decide cuál usar
  según el catálogo de modelos de lenguaje.

### Claude

1. Crear una clave en <https://console.anthropic.com>.
2. Guardarla en **Catálogos → Modelos de lenguaje → editar el modelo de Claude → Clave de la API**. Se guarda
   cifrada con `SECRET_KEY` y no se vuelve a mostrar (solo sus últimos 4 caracteres). Si cambia `SECRET_KEY`,
   hay que volver a escribirla.
   - Alternativa: `ANTHROPIC_API_KEY=sk-ant-...` en `.env` (se usa para los modelos sin clave propia; requiere
     reiniciar el servidor).
3. En el pipeline aparecerá **Claude (Anthropic)** seleccionado por defecto.

Detalles de la integración:
- Una sola llamada por fase y ejecución (todos los enunciados en lote), con **salida estructurada**: el esquema
  JSON solo admite las subcaracterísticas ISO 25010 y los patrones EARS del catálogo.
- Claude no inventa cifras: deja `[marcadores]` que el analista completa, igual que el simulado.
- `fallbacks: "default"`: si los filtros de seguridad rechazan una petición, la API la reintenta sola en el
  modelo alternativo recomendado.
- Los errores (sin clave, clave inválida, sin conexión, límite de uso) se muestran como mensajes y la
  ejecución queda registrada como fallida, sin datos a medias.
- Cada sugerencia guarda qué modelo la generó (`SugerenciaEars.modelo_lenguaje`), lo que permite comparar
  Claude con el simulado.

## Módulos (apps)

| App | Contenido |
|---|---|
| `core` | Panel de métricas (`metricas.py`), historial (`actividad.py`), comando `cargar_demo` |
| `cuentas` | Login, roles, usuarios, perfil |
| `catalogos` | EARS, ISO/IEC 25010, reglas léxicas, fases, plantillas SRS (comando `cargar_catalogos`) |
| `proyectos` | Proyectos y equipo, ingesta, pipeline |
| `requisitos` | Lista, detalle con validación EARS y criterios, matriz de trazabilidad (CSV) |
| `revision` | Bandeja del revisor y flujo de aprobación (`flujo.py`) |
| `documentos` | SRS: vista previa, versiones, DOCX/PDF, glosario |
| `nlp` | Motor de lenguaje (no es una app de Django) |

## Asistente virtual

El chat de la esquina (`apps/asistente/`) responde con Claude y puede **leer** los proyectos que cada usuario ve.

| Archivo | Qué hace |
|---|---|
| `models.py` | Configuración (una fila), conversaciones, mensajes y notas de memoria |
| `prompts.py` | Prompt por defecto y el bloque de contexto por usuario (rol, proyecto abierto, memoria) |
| `herramientas.py` | Consultas de solo lectura que Claude puede pedir: proyectos, resumen, requisitos, detalle, actividad |
| `claude_chat.py` | Ciclo de herramientas con la API de Anthropic |
| `memoria.py` | Cada 3 mensajes, Claude resume en notas lo útil del usuario; se agregan al prompt después |
| `respuestas_fijas.py` | Preguntas frecuentes: respaldo sin clave, con el modelo simulado o si la API falla |
| `servicio.py` | Une todo y aplica los límites |

- **Configuración:** Catálogos base → **Asistente virtual** (`/asistente/configuracion/`, solo administrador): prompt,
  modelo, esfuerzo, acceso a los proyectos, memoria y límites (conversaciones por usuario, mensajes de contexto,
  notas de memoria). Tiene un botón para probar la conexión.
- **Clave de la API:** la del modelo elegido (Catálogos → Modelos de lenguaje) o, si no tiene, `ANTHROPIC_API_KEY` del `.env`.
- **Historial:** botón del reloj en el chat; se guardan las últimas N conversaciones de cada usuario.
- **Memoria:** cada usuario la ve y la borra en **Mi perfil**.

## Página de inicio y registro

- **`/` sin sesión** muestra la página de inicio pública (`apps/portada`, `templates/portada/inicio.html`):
  carrusel, cómo funciona, funciones, roles, cifras reales y preguntas frecuentes. Con sesión, `/` es el panel.
- **Carrusel y preguntas frecuentes:** Catálogos base → pestaña **Página de inicio** (texto, imagen de hasta 3 MB,
  botón, orden, activa y fechas de vigencia). Las imágenes se entregan por `/portada/imagen/<id>/`; el resto de
  `media/` no es público.
- **Registro con aprobación:** «Solicitar acceso» crea una cuenta inactiva y una solicitud. El administrador la
  aprueba (eligiendo analista o revisor) o la rechaza con un motivo en **Usuarios y roles**, y recibe el aviso en la
  campanita. Mientras tanto la persona ve el estado de su solicitud, también si intenta iniciar sesión (solo con la
  contraseña correcta, para no revelar qué correos están registrados).


## Correo: recuperar la contraseña y avisos

- **Recuperar la contraseña:** «¿Olvidaste tu contraseña?» en el inicio de sesión (`/cuentas/clave/olvide/`). Llega un
  enlace que vale 24 horas y sirve una sola vez. Siempre se muestra el mismo mensaje, exista o no la cuenta, y las
  cuentas que esperan aprobación no reciben enlace. El pedido y el cambio quedan en la auditoría.
- **Avisos del flujo** (`apps/revision/notificaciones.py`):
  - al enviar a revisión: un correo por revisor con los requisitos que esperan el dictamen de su función;
  - al observar o aprobar: a los analistas responsables (los del módulo, si no el líder, si no todos).
- **Avisos de cuenta** (`apps/cuentas/solicitudes.py`): a los administradores cuando alguien se registra, y a la
  persona cuando su solicitud se aprueba o se rechaza.
- Cada usuario puede apagar los avisos del flujo en **Mi perfil**; los correos de su cuenta llegan siempre.
- Los correos salen al confirmarse la acción y, si el servidor de correo falla, la acción igual se guarda (el error
  queda en el log).
- **Configuración** (`.env`, ver `.env.example`): `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
  `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` y `SITIO_URL` (dirección para los enlaces). **Sin
  `EMAIL_HOST` los correos se escriben en la consola del servidor**, útil para desarrollar y para la demo.

## Seguridad del inicio de sesión

- **Bloqueo por intentos fallidos** (`apps/cuentas/bloqueo.py`): 5 fallos sobre una cuenta (sumando los intentos
  por usuario y por correo) o 20 desde una misma IP, en 15 minutos, bloquean el ingreso hasta que pase la ventana.
  Durante el bloqueo no se comprueba la contraseña, ni siquiera la correcta. Desde el 3.º fallo se avisa cuántos
  intentos quedan. Al bloquearse, el dueño recibe un correo y queda en la auditoría. El administrador ve la marca
  «Bloqueada» en **Usuarios y roles** y puede desbloquear antes.
- **Cierre por inactividad** (`apps/cuentas/sesion.py`): 30 minutos sin actividad, u 8 horas si se marcó «Mantener
  sesión iniciada». Dos minutos antes aparece «¿Sigues ahí?» con **Seguir conectado**; si otra pestaña tuvo
  actividad, el aviso no aparece. Al volver a entrar se regresa a la página donde se estaba.
- Los límites se cambian en el `.env`: `BLOQUEO_INTENTOS_CUENTA`, `BLOQUEO_INTENTOS_IP`, `BLOQUEO_VENTANA_MIN`,
  `SESION_INACTIVIDAD_MIN`, `SESION_INACTIVIDAD_RECORDAR_HORAS`.

## Despliegue (producción)

Trazia arranca en **modo producción si el `.env` no dice `DEBUG=True`**. En ese modo:

- se niega a arrancar sin una `SECRET_KEY` propia de 50 caracteres o más;
- sirve los estáticos con **WhiteNoise** (comprimidos y versionados) y la aplicación con **Gunicorn**;
- fuerza **HTTPS**: cookies seguras, redirección y HSTS de 30 días (`HTTPS=False` solo para una demo sin certificado);
- los archivos subidos (`media/`) siguen sin ser públicos: se entregan por vistas que controlan el acceso;
- `/salud/` responde 200 si la aplicación y la base de datos funcionan (para Docker o el proveedor de hosting);
- los errores se escriben en la consola, donde los recoge Docker o el proveedor.

`python manage.py check --deploy` queda sin advertencias (la prueba `apps.core.tests_produccion` lo verifica).

### Con Docker (un servidor propio o una VPS)

```bash
cp .env.example .env          # completa DEBUG=False, SECRET_KEY, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS y DB_PASSWORD
docker compose up -d --build  # PostgreSQL + Trazia en el puerto 8000; aplica las migraciones al arrancar
# Solo la primera vez:
docker compose exec web python manage.py cargar_catalogos
docker compose exec web python manage.py createsuperuser
```

Delante conviene un proxy con certificado (Nginx, Caddy o el del proveedor) que reenvíe a `localhost:8000`.
Los datos quedan en los volúmenes `datos_postgres` y `archivos_subidos`.

### Sin Docker (Linux)

```bash
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate
gunicorn -c gunicorn.conf.py config.wsgi
```

### Lista antes de publicar

- [ ] `DEBUG=False`, `SECRET_KEY` nueva, `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` con el dominio real
- [ ] Contraseña fuerte para PostgreSQL y respaldo periódico (`pg_dump`) de la base y del volumen de archivos
- [ ] Correo configurado (`EMAIL_HOST`...) y `SITIO_URL` con el dominio real, para los enlaces de los avisos
- [ ] Claves de Claude en Catálogos o `ANTHROPIC_API_KEY`
- [ ] Cambiar las contraseñas de las cuentas de demostración, o no crearlas (los botones de demo solo salen con `DEBUG=True`)

## Exportar requisitos a Excel

En **Requisitos**, «Exportar a Excel» descarga un `.xlsx` con lo mismo que se ve en la lista (búsqueda, tipo,
módulo, prioridad, estado y «Solo mis módulos»). Trae tres hojas: **Requisitos** (atributos, enunciado, texto de
origen, defectos y observaciones abiertas, ronda y versión), **Criterios de aceptación** (Dado · Cuando · Entonces)
e **Información** (proyecto, filtros aplicados, quién y cuándo exportó). El archivo lo genera `apps/core/xlsx.py`
sin librerías externas; la exportación queda en la auditoría.

## Tema oscuro y accesibilidad

- **Tema:** botón de la barra superior con *Claro*, *Oscuro* y *Como el sistema* (por defecto). Se recuerda en el
  navegador y se aplica antes de pintar la página, sin destello. Los tokens oscuros están en `static/css/tema.css`;
  los gráficos toman sus colores de las mismas variables y se repintan al cambiar de tema. La vista previa del SRS
  sigue clara, como una hoja impresa.
- **Accesibilidad (WCAG 2.1):** enlace «Saltar al contenido», foco visible al usar el teclado, todos los campos con
  nombre para lectores de pantalla, íconos decorativos ocultos a los lectores, página actual del menú anunciada,
  sin animaciones si el sistema pide menos movimiento y más contraste si lo pide. La prueba
  `apps.core.tests_accesibilidad` revisa todas las plantillas y falla si aparece un campo sin etiqueta, una imagen
  sin `alt` o un botón de solo ícono sin nombre.
