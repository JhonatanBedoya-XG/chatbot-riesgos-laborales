# Chatbot de riesgos laborales

API REST con **FastAPI** que simula un chatbot experto en **evaluación de riesgos laborales** usando la API de OpenAI (o, de forma opcional y gratuita, Google Gemini a través de su endpoint compatible con OpenAI). Guarda los usuarios y el historial de preguntas y respuestas en **SQLite** (con SQLModel).

## Inicio rápido

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # Windows  (Linux/macOS: cp .env.example .env)
# Edita .env y pon tu OPENAI_API_KEY (o usa Gemini gratis: ver "Proveedor del modelo")
uvicorn app.main:app --reload
```

Abre **http://127.0.0.1:8000/docs** para ver y probar todos los endpoints en Swagger.

> Ejecuta los comandos desde la raíz del proyecto: ahí se crea `database.db` automáticamente al arrancar.

## Endpoints

| Método | Ruta | Qué hace | Respuestas |
|---|---|---|---|
| `POST` | `/init_user` | Crea un usuario con un rol (por defecto `risk_expert`). | 201 creado · 400 rol inexistente · 409 usuario repetido · 422 datos inválidos · 500 fallo al guardar |
| `POST` | `/ask` | Envía una pregunta al chatbot con el rol del usuario, guarda la interacción y devuelve la respuesta. | 200 · 404 usuario inexistente · 422 · 500 configuración o guardado · 502 / 503 / 504 fallo del proveedor del modelo |
| `GET` | `/history/{username}` | Devuelve todas las preguntas y respuestas del usuario, de la más antigua a la más reciente. | 200 · 404 usuario inexistente |
| `GET` | `/health` | Estado del servicio y de la conexión con la base de datos. | 200 conectado · 503 base de datos no disponible |

### Ejemplo de uso

```bash
curl -X POST http://127.0.0.1:8000/init_user -H "Content-Type: application/json" -d "{\"username\": \"ana\"}"
curl -X POST http://127.0.0.1:8000/ask -H "Content-Type: application/json" -d "{\"username\": \"ana\", \"message\": \"¿Qué riesgos tiene el trabajo en alturas?\"}"
curl http://127.0.0.1:8000/history/ana
curl http://127.0.0.1:8000/health
```

**Nombre de usuario:** letras (con tildes o ñ), números, `.`, `_` o `-`, con un solo espacio entre palabras y de 1 a 50 caracteres. Son válidos `ana`, `Jhonatan David` y `José Peña`; no lo son `ana/maria` (la `/` partiría la URL de `/history/{username}`) ni `ana  maria` (dos espacios). Los espacios del inicio y del final se ignoran.

## Errores

Todas las respuestas de error tienen el mismo formato, para que un programa pueda reaccionar por `code` y una persona entienda qué pasó con `message` y `details`:

```json
{
  "error": {
    "code": "USER_NOT_FOUND",
    "message": "El usuario 'ana' no existe. Créalo primero con /init_user",
    "details": {"username": "ana"},
    "path": "/ask"
  }
}
```

| HTTP | `code` | Cuándo ocurre |
|---|---|---|
| 400 | `INVALID_ROLE` | El rol enviado a `/init_user` no existe (`details` lista los disponibles). |
| 404 | `USER_NOT_FOUND` | El usuario no existe. |
| 404 | `ROUTE_NOT_FOUND` | La ruta no existe. |
| 405 | `METHOD_NOT_ALLOWED` | El método HTTP no está permitido en esa ruta. |
| 409 | `USER_ALREADY_EXISTS` | El nombre de usuario ya está en uso. |
| 422 | `VALIDATION_ERROR` | Los datos no cumplen el formato; `details.errors` indica cada campo, el problema en español y el valor recibido. |
| 500 | `ROLE_NOT_CONFIGURED` | El rol guardado del usuario ya no está en `config.yaml`. |
| 500 | `PROVIDER_NOT_CONFIGURED` | El proveedor elegido o su API key no están configurados (`details` indica qué variable falta). |
| 500 | `STORAGE_ERROR` | La base de datos no pudo guardar; se hace `rollback`. |
| 500 | `INTERNAL_ERROR` | Error no previsto; la traza completa queda en el log. |
| 502 | `PROVIDER_AUTH_FAILED` | El proveedor rechazó la API key. |
| 502 | `PROVIDER_MODEL_NOT_FOUND` | El proveedor no tiene el modelo configurado. |
| 502 | `PROVIDER_CONNECTION_ERROR` | No se pudo conectar con el proveedor. |
| 502 | `PROVIDER_EMPTY_ANSWER` | El proveedor devolvió una respuesta vacía. |
| 502 | `PROVIDER_ERROR` | Otro error del proveedor. |
| 503 | `PROVIDER_RATE_LIMITED` | Se superó el límite de peticiones o la cuota del proveedor. |
| 503 | `PROVIDER_UNAVAILABLE` | El proveedor está saturado o caído. |
| 504 | `PROVIDER_TIMEOUT` | El proveedor tardó más que `llm.timeout_seconds`. |

En los errores del proveedor, `details` incluye `provider`, `model` y `upstream_status` (el código que respondió el proveedor); la API key nunca se incluye. Cada error queda además en el log del servidor con método, ruta, código y detalles, y los errores del proveedor registran también el mensaje original y el tiempo de respuesta.

## Configuración

| Dónde | Qué contiene |
|---|---|
| `.env` | **Solo secretos y la elección de proveedor**: `OPENAI_API_KEY`, `GEMINI_API_KEY` y `LLM_PROVIDER`. Está en `.gitignore`; usa `.env.example` como plantilla. |
| `config.yaml` | Todo lo demás, con cada clave comentada: título de la API, URL de la BD, proveedores del modelo (`llm.providers`: URL, variable de la key y modelo de cada uno), timeout, reintentos, roles del chatbot y nivel de logs. |

Para añadir un rol nuevo, agrega una entrada en `chatbot.roles` de `config.yaml` con su instrucción de sistema.

> Sin key la app funciona y `/ask` responde 500 con un mensaje que indica qué variable falta. Las pruebas no necesitan key.

### Proveedor del modelo

El chatbot usa la librería oficial `openai` con cualquier proveedor compatible con su API. Por defecto usa **OpenAI**, que necesita una key con saldo.

| Proveedor | Costo | Cómo usarlo en `.env` |
|---|---|---|
| OpenAI (por defecto) | De pago | `LLM_PROVIDER=openai` y `OPENAI_API_KEY=sk-...` |
| Google Gemini | Plan gratuito con límites diarios | `LLM_PROVIDER=gemini` y `GEMINI_API_KEY=...` (key gratis en [Google AI Studio](https://aistudio.google.com/apikey)) |

Después de cambiar `.env`, reinicia uvicorn. La URL y el modelo de cada proveedor están en `config.yaml`; para añadir otro proveedor compatible con OpenAI basta con una entrada nueva en `llm.providers`. En el plan gratuito, Google puede usar las preguntas para mejorar sus productos: no envíes datos sensibles.

## Pruebas y calidad

```bash
python -m pytest -v      # 59 pruebas; usan una BD en memoria y un OpenAI simulado
pyright                  # verificación estática de tipos (configurada en pyrightconfig.json)
```

| Archivo | Qué prueba |
|---|---|
| `tests/test_endpoints.py` | Los 4 endpoints: casos de éxito y de error, el formato común de errores (validación en español, JSON inválido, ruta o método inexistente, error no previsto, cuota del proveedor), nombres compuestos y con tildes, duplicados simultáneos, límites de longitud, espacios en los textos, que `/ask` envía el prompt del rol del usuario, orden del historial y que solo se guardan respuestas exitosas. |
| `tests/test_config_loader.py` | Lectura de `config.yaml`: archivo válido, inexistente y con formato incorrecto. |
| `tests/test_openai_client.py` | Cliente del modelo con un cliente falso: falta de API key, fallo de la librería, respuestas vacías, respuesta correcta, proveedor por defecto, proveedor desconocido, el código y el HTTP de cada tipo de fallo del proveedor (timeout, conexión, key, cuota, modelo, saturación) y que cada proveedor (OpenAI y Gemini) usa su URL, key, modelo y opciones. |

Resultado de Pyright (0 errores):

![Ejecución de Pyright](docs/pyright.png)

## Estructura del proyecto

```
app/
├── main.py            # Punto de entrada: logging, creación de tablas y app FastAPI
├── routes.py          # Controladores: endpoints y su documentación en Swagger
├── error_handlers.py  # Convierte cualquier error en la respuesta JSON común y lo registra en el log
├── services.py        # Lógica de negocio (sin HTTP): usuarios, preguntas, historial
├── openai_client.py   # Única pieza que habla con el proveedor del modelo (OpenAI o Gemini)
├── database.py        # Engine de SQLite, creación de tablas, sesiones y health check
├── models.py          # Tablas User y Message (SQLModel)
├── schemas.py         # Modelos de entrada y salida de la API (Pydantic)
├── exceptions.py      # Errores propios, cada uno con su código HTTP y su código estable
├── config_loader.py   # Lee config.yaml y el archivo .env
└── logging_setup.py   # Configura el módulo logging
tests/                 # Pruebas con pytest
docs/                  # Diagrama de secuencia y captura de Pyright
config.yaml            # Configuración comentada
```

## Decisiones técnicas

| Decisión | Por qué |
|---|---|
| Capas `routes` → `services` → `models` | Cada capa tiene una responsabilidad: los controladores hablan HTTP, los servicios aplican las reglas de negocio y no dependen de HTTP, así que se pueden probar y reutilizar. |
| Errores propios con manejador central | Cada error (`UserNotFoundError`, `ChatbotServiceError`…) sabe su código HTTP y su `code`; los servicios lo lanzan con sus `details` y `error_handlers.py` responde siempre con el mismo formato. Las rutas quedan sin `try/except`. Un error de configuración del servidor es 500; un fallo del proveedor externo es 502, 503 o 504 según el caso. |
| Proveedor aislado en `openai_client.py` | Cambiar de proveedor (OpenAI o Gemini) es solo configuración, y simularlo en pruebas implica reemplazar una sola función. Sus errores se registran en el log y el cliente recibe un mensaje claro. |
| Chat Completions con rol `system` | El rol del usuario (definido en `config.yaml`) se envía como instrucción de sistema antes de su pregunta. |
| `username` único | Evita historiales ambiguos. La BD tiene una restricción `unique` como respaldo ante peticiones simultáneas. |
| Endpoints síncronos (`def`) | Código más simple; FastAPI los ejecuta en un pool de hilos, así que no bloquean el servidor. |
| Secretos en `.env`, resto en `config.yaml` | La key nunca llega a Git; la configuración normal sí se versiona y documenta. |
| Pruebas con BD en memoria y OpenAI simulado | Rápidas, aisladas, sin coste y deterministas. |

El flujo completo de cada endpoint está en el [diagrama de secuencia](docs/sequence_diagram.md).

## Historial de commits

Se usa [Conventional Commits](https://www.conventionalcommits.org/): `feat`, `fix`, `test`, `docs`, `chore`, `refactor`.

## Limitaciones conocidas

- El chatbot no recuerda preguntas anteriores: cada pregunta se envía sola al modelo.
- No hay autenticación ni paginación del historial.
- Las tablas se crean con `create_all`; cambios en los modelos requerirían migraciones (Alembic).
