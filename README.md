# 🤖 ComercIA — Agente Vendedor (IA + RAG)

**ComercIA** es una arquitectura lista para producción y 100% replicable de un **agente vendedor consultivo con IA**. En esta versión funciona únicamente con **WhatsApp (vía WAHA)**, pero su diseño desacoplado está preparado para ampliarse fácilmente a **Telegram, Instagram, Webchat, Messenger u otros canales** sin modificar el núcleo del agente.

Es **agnóstico al rubro y al canal**: no contiene precios ni datos de negocio hardcodeados en el código fuente. Cualquier empresa o equipo comercial puede clonar el repositorio, configurar su `.env`, cargar sus propios servicios y FAQs en caliente mediante la API administrativa (Swagger `/docs` o CLI) y conectar los canales de mensajería que necesite.

---

## Tecnologías Utilizadas

| Área | Tecnologías |
| :--- | :--- |
| **Lenguaje y Tipado** | Python 3.12+, `type-hints` estrictos, Pydantic v2, `pydantic-settings` |
| **API y Servidor** | FastAPI (async), Uvicorn, Swagger UI / OpenAPI |
| **IA, Agente y RAG** | LangChain (`langchain-core`), NVIDIA NIM (`langchain-nvidia-ai-endpoints` para LLM y Embeddings), `langchain-postgres` |
| **Base de Datos** | PostgreSQL 18, extensión vectorial `pgvector`, SQLAlchemy 2.0 (async), `psycopg` (v3) |
| **Canal y HTTP** | WAHA (WhatsApp HTTP API), `httpx` (`AsyncClient`) |
| **Calidad y Testing** | `mypy` (modo estricto), `ruff`, `pytest`, `pytest-asyncio` |
| **Infraestructura** | Docker (multi-stage build), `uv`, Docker Compose, Dokploy |

---

## Características Principales

- **Agente vendedor consultivo con Tool Calling (`langchain-core` + NVIDIA NIM):**
  - Consulta información oficial del negocio antes de responder precios o condiciones (`search_knowledge_base`).
  - Califica y guarda prospectos de forma incremental en un mini-CRM en PostgreSQL (`upsert_lead`).
  - Deriva conversaciones a un asesor humano cuando corresponde, pausa el bot automáticamente (`bot_paused = true`) y envía una alerta con resumen al WhatsApp del equipo comercial (`handoff_to_human`).
  - Registra objeciones, dudas sin respuesta, dolores del cliente y señales de compra para análisis posterior (`log_sales_insight`).
- **Doble colección vectorial sobre un único PostgreSQL (`pgvector` + `langchain-postgres`):**
  - `business_knowledge`: catálogo, precios y FAQs (**solo lectura** para el agente vendedor; CRUD protegido para el administrador).
  - `sales_insights`: inteligencia comercial consultable en lenguaje natural mediante `POST /admin/insights/ask` y depurable vía `DELETE /admin/insights/{id}`.
- **Modelo de datos genérico y extensible:** tabla `leads` con atributos universales + columna `extra_data` en **`JSONB`** para adaptarse a cualquier industria sin migraciones destructivas.
- **UX real de WhatsApp:** `MessageDebouncer` por `chat_id` (agrupa mensajes partidos consecutivos con reinicio de timer + tope máximo `max_wait`), deduplicación idempotente por `external_message_id`, indicador de leído (`seen`) y estado `typing`.
- **Arquitectura multicanal escalable (`MessagingChannel` Protocol):** WhatsApp (vía WAHA) viene listo como canal principal, pero el núcleo de **ComercIA** no depende de WAHA. Todos los canales traducen sus eventos al DTO interno `IncomingMessage` y las tablas `leads` y `messages` guardan el `channel` de origen. Agregar **Telegram, Instagram, Webchat o Messenger** solo requiere crear un adaptador en `app/channels/<canal>/` y su ruta webhook, sin tocar una sola línea del agente ni del RAG.
- **Seguridad:** autenticación en tiempo constante (`hmac.compare_digest`) para endpoints `/admin/*` (`X-API-Key`) y webhook WAHA (`X-Webhook-Secret`), e inyección segura de `chat_id` por closure en las tools para prevenir manipulación cruzada entre usuarios.

---

## Arquitectura

```mermaid
flowchart TD
    WA["Cliente WhatsApp"] <--> WAHA["WAHA (Gateway WhatsApp)"]
    WAHA <-->|"Webhook / httpx Async"| API["FastAPI + MessageDebouncer"]

    subgraph BACKEND["Backend ComercIA"]
        API --> ORCH["ConversationService"]
        ORCH <--> AGENT["AgentRunner + 4 Tools"]
    end

    ORCH <-->|"Historial y Leads"| DB[("PostgreSQL + pgvector")]
    AGENT <-->|"RAG e Insights"| DB
    AGENT <-->|"Chat + Embeddings"| NIM["NVIDIA NIM"]
```

### Cómo escalar a otros canales (Telegram, Webchat, Instagram, etc.)

**ComercIA** no está limitado a WhatsApp. Para sumar cualquier nuevo canal sin modificar el agente, el RAG ni las tablas de PostgreSQL:
1. Creá un módulo en `app/channels/<nuevo_canal>/` que implemente el protocolo `MessagingChannel` (`send_text`, `send_seen`, `start_typing`, `stop_typing`).
2. Creá un adaptador que traduzca el payload entrante al DTO interno `IncomingMessage(channel="<nuevo_canal>", ...)`.
3. Registrá su endpoint webhook en `app/api/routes/` apuntando al mismo `MessageDebouncer`.

---

## Estructura del Proyecto

```text
comercia/
├── app/
│   ├── main.py                  # Entrypoint FastAPI y ciclo de vida (lifespan)
│   ├── core/                    # Configuración (pydantic-settings), logging y excepciones
│   ├── api/
│   │   ├── deps.py              # Dependencias e implementación de seguridad X-API-Key
│   │   ├── router.py            # Registro central de routers
│   │   └── routes/              # health, waha, knowledge, insights, leads
│   ├── channels/
│   │   ├── base.py              # Protocol MessagingChannel (desacoplamiento de canal)
│   │   └── waha/                # Schemas Pydantic, adapter de filtrado y cliente httpx async
│   ├── agent/                   # Factory NVIDIA NIM, prompts, 4 tools tipadas y AgentRunner
│   ├── rag/                     # DualVectorStore (pgvector) y lector de Markdown
│   ├── db/                      # Engine async SQLAlchemy, modelos Lead/Message y repositorios
│   ├── schemas/                 # DTO interno independiente del canal (`IncomingMessage`)
│   └── services/                # MessageDebouncer, ConversationService e InsightsService
├── knowledge.example/           # Documentos ficticios de ejemplo (plantilla replicable)
├── scripts/
│   └── push_knowledge.py        # CLI para subir tu carpeta privada knowledge/ vía API
├── tests/                       # Pruebas unitarias e integración con pytest
├── Dockerfile                   # Multi-stage con uv sync --no-dev y usuario no-root
├── docker-compose.dev.yml       # Entorno local (Postgres pgvector + WAHA)
├── pyproject.toml               # Dependencias prod/dev + config de ruff, mypy y pytest
├── .env.example                 # Variables de entorno de la API Python (`comercia-api`)
├── .env.postgres.example        # Variables del servicio PostgreSQL en Dokploy
└── .env.waha.example            # Variables del servicio WAHA en Dokploy
```

---

## Modelo de Datos (PostgreSQL)

Al iniciar la aplicación se habilita automáticamente la extensión `vector` y se crean **4 tablas** en PostgreSQL:

1. **`leads`** *(SQLAlchemy)*: `id`, `chat_id` (único), `channel`, `name`, `email`, `company`, `interest`, `summary`, `extra_data` (`JSONB`), `status` (`new`, `qualifying`, `qualified`, `handed_off`, `closed`), `bot_paused`, `created_at`, `updated_at`.
2. **`messages`** *(SQLAlchemy)*: `id`, `chat_id`, `channel`, `external_message_id` (único para idempotencia), `role` (`user` / `assistant`), `content`, `created_at`.
3. **`langchain_pg_collection`** *(`langchain-postgres`)*: registra las 2 colecciones lógicas (`business_knowledge` y `sales_insights`).
4. **`langchain_pg_embedding`** *(`langchain-postgres`)*: almacena cada documento con su `id` estable, texto original, vector de NVIDIA (`embedding`) y metadatos `JSONB` (`cmetadata`).

---

## Desarrollo Local

### 1. Clonar y configurar entorno

```bash
git clone <URL_DE_TU_REPO>
cd comercia
cp .env.example .env
```

Completá en `.env` al menos tu `NVIDIA_API_KEY` (obtenible en [build.nvidia.com](https://build.nvidia.com/)) y tus claves `ADMIN_API_KEY` / `WAHA_API_KEY`.

### 2. Instalar dependencias (con `uv` o `pip`)

Con **uv** (recomendado):
```bash
uv sync
```

O con **pip** estándar:
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/Mac: source .venv/bin/activate
pip install -e .
pip install ruff mypy pytest pytest-asyncio
```

### 3. Levantar PostgreSQL (`pgvector`) y WAHA en local *(opcional)*

```bash
docker compose -f docker-compose.dev.yml up -d
```

### 4. Iniciar la API

```bash
uvicorn app.main:app --reload --port 8000
```

Abrí Swagger UI en `http://localhost:8000/docs`.

### 5. Cargar la base de conocimiento

Podés cargar documentos de **dos formas**:
- **Desde Swagger UI (`/docs`)**: hacé clic en **Authorize**, ingresá tu `ADMIN_API_KEY` y usá `POST /admin/knowledge`.
- **Desde la terminal con el script CLI**:
  ```bash
  # Copiá los ejemplos a tu carpeta privada (ignorada por Git) y editalos con tu negocio:
  cp -r knowledge.example knowledge

  # Subilos a tu API local o a producción en Dokploy:
  python scripts/push_knowledge.py --dir knowledge --url http://localhost:8000 --api-key TU_ADMIN_API_KEY
  ```

### 6. Calidad de código y Tests

```bash
ruff check .
mypy app tests scripts
pytest
```

---

## Guía de Despliegue en Producción (Dokploy)

Para producción en **Dokploy**, la buena práctica es desplegar **3 servicios independientes** dentro del mismo proyecto (y conectados por la red interna de Docker) para aislar el ciclo de vida de la base de datos y de la sesión de WhatsApp respecto a los deploys de tu código Python.

> **Importante:** No necesitás crear repositorios de GitHub para PostgreSQL ni para WAHA; ambos se despliegan directamente desde sus imágenes oficiales de Docker en Dokploy.

### Paso 1: Crear el servicio de PostgreSQL con `pgvector`
1. En Dokploy, entrá a tu proyecto → **Create Service → Database → PostgreSQL**.
2. En **Docker Image**, reemplazá la imagen estándar por:
   ```text
   pgvector/pgvector:pg18
   ```
   *(Importante en Postgres 18+: en **Advanced → Volumes**, cambiá el Mount Path del volumen de `/var/lib/postgresql/data` a `/var/lib/postgresql`).*
3. Configurá usuario, contraseña y base de datos siguiendo [`.env.postgres.example`](.env.postgres.example).
4. Desplegá el servicio y copiá el **Internal Connection URL** para armar tu `DATABASE_URL`:
   ```text
   postgresql+psycopg://USUARIO:PASSWORD@INTERNAL_HOST:5432/comercia
   ```
   *(Asegurate de cambiar `postgresql://` por `postgresql+psycopg://` requerido por SQLAlchemy async + psycopg3).*

### Paso 2: Crear el servicio de WAHA (WhatsApp HTTP API)
1. En Dokploy → **Create Service → Application** → **Provider: Docker**, usando la imagen:
   ```text
   devlikeapro/waha:latest
   ```
2. En **Advanced → Volumes → Add Volume → Volume Mount**, montá un volumen persistente en **`/app/.sessions`** (para no perder el QR de WhatsApp al reiniciar).
3. En **Environment**, pegá las variables de [`.env.waha.example`](.env.waha.example) con tus valores reales *(dejando `WHATSAPP_HOOK_URL` comentada por ahora, hasta crear `comercia-api` en el Paso 3)*.
4. *(Opcional recomendado)* En **Domains**, asignale un dominio con HTTPS apuntando al puerto **`3000`** para abrir `/dashboard` desde el navegador (si preferís no exponer WAHA a internet, podés acceder temporalmente por túnel SSH o borrarle el dominio después de escanear el QR).
5. Desplegá WAHA, abrí `/dashboard` e iniciá sesión con `WAHA_DASHBOARD_USERNAME` y `WAHA_DASHBOARD_PASSWORD`.
   *(La primera vez que entres, si el Worker figura desconectado, tocá el ícono de llave/lápiz en la tabla **Workers** y pegá tu `WAHA_API_KEY` para conectarlo).*
6. Iniciá la sesión `default` y escaneá el código QR desde WhatsApp (*Dispositivos vinculados*).

### Paso 3: Desplegar `comercia-api` desde GitHub
1. En Dokploy → **Create Service → Application** (conectada a este repo de GitHub) con **Build Type: Dockerfile** (`uv sync --no-dev`).
2. En **Environment Variables**, cargá las variables de `.env.example` con tus valores de producción *(en `APP_ENV=production` la app valida al arrancar que ninguna clave esté vacía o con valores de ejemplo)*:
   - `APP_ENV=production`
   - `BUSINESS_NAME="Nombre de tu negocio"`
   - `ADMIN_API_KEY=clave-aleatoria-segura-min-16-chars`
   - `WAHA_WEBHOOK_SECRET=secreto-aleatorio-min-12-chars`
   - `DATABASE_URL=postgresql+psycopg://USUARIO:PASSWORD@INTERNAL_HOST:5432/comercia`
   - `NVIDIA_API_KEY=nvapi-...`
   - `WAHA_BASE_URL=http://NOMBRE_INTERNO_WAHA:3000` *(el nombre interno aparece en letras chicas debajo del título del servicio en Dokploy, ej. `comercia-waha-xxxxxx`)*
   - `WAHA_API_KEY=tu-api-key-segura-de-waha`
   - `OWNER_WHATSAPP_CHAT_ID=54911XXXXXXXX@c.us` *(opcional, para recibir alertas de handoff)*
3. Asigná un dominio con HTTPS apuntando al puerto **`8000`**.
4. Desplegá y verificá que `https://tu-dominio.com/ready` responda `{"status": "ready", "database": "connected"}`.
5. **Conectar WAHA → `comercia-api`:** copiá el nombre interno de `comercia-api` en Dokploy, volvé al **Environment** de WAHA, descomentá `WHATSAPP_HOOK_URL=http://NOMBRE_INTERNO_COMERCIA_API:8000/webhooks/waha` (junto al header `X-Webhook-Secret`) y dale a **Redeploy** en WAHA.

### Paso 4: Cargar tu conocimiento real (sin subirlo a GitHub)
Una vez levantada la API en Dokploy, cargá tus servicios y precios reales desde Swagger (`https://tu-dominio.com/docs` → `POST /admin/knowledge`, usando la plantilla JSON de [`knowledge.example/swagger_examples.json`](knowledge.example/swagger_examples.json)) o con el script CLI:

```bash
export ADMIN_API_KEY=tu-admin-api-key   # En PowerShell: $env:ADMIN_API_KEY="tu-admin-api-key"
python scripts/push_knowledge.py --dir knowledge --url https://tu-dominio.com
```

---

## Endpoints Principales

| Método | Ruta | Auth | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Pública | Liveness check del proceso FastAPI. |
| `GET` | `/ready` | Pública | Readiness check (verifica conectividad con PostgreSQL). |
| `POST` | `/webhooks/waha` | `X-Webhook-Secret` *(obligatorio en prod)* | Receptor de eventos de WAHA (responde rápido y encola en debouncer). |
| `GET` / `POST` / `DELETE` | `/admin/knowledge` | `X-API-Key` | CRUD de documentos de negocio en `business_knowledge`. |
| `GET` / `DELETE` | `/admin/insights` | `X-API-Key` | Listar y depurar insights comerciales en `sales_insights`. |
| `POST` | `/admin/insights/ask` | `X-API-Key` | Consulta en lenguaje natural al analista IA sobre objeciones y dudas. |
| `GET` | `/admin/leads` | `X-API-Key` | Listar prospectos capturados en PostgreSQL. |
| `PATCH` | `/admin/leads/{chat_id}/pause` | `X-API-Key` | Pausar o reactivar manualmente el bot en un chat específico. |

---

Desarrollado por Jsoza