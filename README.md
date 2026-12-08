# STA · Sistema de Tiquetes Aéreos de AVIANCO

Proyecto de Laboratorio de Software (UTP, 2026-2). AVIANCO es una aerolínea ficticia.

- Requisitos: [`docs/srs.md`](docs/srs.md) · Historias: [`docs/historias-de-usuario.md`](docs/historias-de-usuario.md) · Contrato de la API: [`docs/api/`](docs/api/)
- Diseño visual: [`DESIGN.md`](DESIGN.md)
- Cómo trabajamos (ramas, commits, PRs, módulos y dueños): [`AGENTS.md`](AGENTS.md)
- Informes de las pruebas integrales: [`docs/pruebas/`](docs/pruebas/)

## Qué incluye

El trabajo se hizo en cuatro iteraciones; cada una tiene su informe de prueba integral, sin mocks, en [`docs/pruebas/`](docs/pruebas/):

1. **Usuarios, vuelos y noticias:** registro, verificación de correo, sesión, administradores, ciudades, vuelos, promociones y noticias.
2. **Búsqueda, carrito, reserva, compra y monedero:** búsqueda con filtros, reservas con vencimiento, compras con el monedero, tarjetas y recargas.
3. **Cancelaciones, check-in, sillas y muro:** cancelación de compras y de vuelos por fuerza mayor, check-in, cambio de silla y muro de mensajes con respuesta de los administradores.
4. **Recomendación, chatbot y auditoría:** recomendaciones personalizadas y correo semanal, chatbot con el modelo de lenguaje (reglas del negocio, consulta de vuelos y de los datos del cliente, escalamiento al muro) y consulta de la auditoría.

## Requisitos

Solo necesitas **Git** y **Docker** con Docker Compose v2. No instales Python, Node ni dependencias en tu máquina: todo corre en contenedores.

- **Linux**: Docker Engine y el plugin `docker compose`. Agrega tu usuario al grupo `docker` (`sudo usermod -aG docker $USER` y vuelve a iniciar sesión) para no usar `sudo`.
- **Windows**: instala WSL2 con Ubuntu y Docker Desktop con la integración de WSL2 activada. **Clona el repo dentro de WSL2** (por ejemplo en `~/proyectos/sta`), no en `C:\` ni en `/mnt/c/...`: desde el disco de Windows la recarga en caliente no detecta los cambios y todo va mucho más lento. Abre el proyecto con VS Code y la extensión WSL (`code .` desde la terminal de Ubuntu).
- **macOS**: Docker Desktop.

## Levantar el proyecto

```bash
git clone https://github.com/Bard-o/sta.git
cd sta
cp .env.example .env
docker compose up -d --build
```

La primera vez tarda unos minutos. Al arrancar, el backend aplica las migraciones y crea el usuario root con `ROOT_USERNAME` y `ROOT_PASSWORD` del `.env`.

| Servicio | URL |
|---|---|
| Frontend (Vite, recarga en caliente) | http://localhost:5173 |
| API | http://localhost:8000/api/v1 |
| Documentación interactiva de la API | http://localhost:8000/docs |
| Correo de desarrollo (mailpit) | http://localhost:8025 |
| PostgreSQL | `localhost:5432` (usuario, clave y base en `.env`) |

Entra a http://localhost:5173/login con el root del `.env` (`root` / `CambiaEsta123` en el ejemplo).

Comandos del día a día:

```bash
docker compose up -d               # levantar sin reconstruir
docker compose logs -f backend     # ver logs de un servicio
docker compose down                # apagar (conserva la base de datos)
docker compose down -v             # apagar y borrar la base de datos y node_modules
```

Reconstruye con `docker compose up -d --build` cuando cambien dependencias (`pyproject.toml`, `package.json`) o un Dockerfile.

### Configuración (`.env`)

`.env.example` documenta cada variable. Las que más se tocan:

- **Reglas de negocio** (`LIMITE_VENTA_*_HORAS`, `VIGENCIA_RESERVA_HORAS`, `APERTURA_CHECKIN_HORAS`, …): los valores del SRS, configurables sin cambiar código (RNF-23). Tras cambiar una: `docker compose up -d backend`.
- **Chatbot** (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODELO`, `LLM_MODELOS_RESPALDO`): cualquier proveedor compatible con OpenAI; en desarrollo usamos OpenRouter. **Es opcional**: sin clave el backend arranca igual y el chatbot responde «no disponible». La clave va solo en tu `.env` (nunca en el repo) y conviene ponerle un tope de gasto en el proveedor.
- **Tareas programadas** (vencer reservas, pasar vuelos a realizados, correo semanal): corren dentro del backend. `PLANIFICADOR_ACTIVO=false` las apaga.
- **Frontend sin backend**: `VITE_API_MOCK=true` simula la API con MSW (`frontend/src/mocks`). Por defecto está en `false`: el frontend habla con la API real.

## Tests y lint

Backend (pytest usa una base de datos aparte, `sta_test`, que se crea y migra sola en cada corrida; los tests del chatbot simulan el modelo de lenguaje, así que no hacen falta clave ni red):

```bash
docker compose run --rm backend uv run pytest
docker compose run --rm backend uv run pytest app/modules/<modulo>   # un solo módulo
docker compose run --rm backend uv run ruff check .
docker compose run --rm backend uv run ruff format --check .
```

Si varias personas o agentes corren pytest a la vez sobre el mismo `db`, se pisan: cada uno puede usar su base con `-e TEST_DATABASE_URL=postgresql+psycopg://sta:sta@db:5432/sta_test_<nombre>`.

Frontend:

```bash
docker compose run --rm frontend npm test
docker compose run --rm frontend npm run lint
docker compose run --rm frontend npm run format:check
docker compose run --rm frontend npm run typecheck
docker compose run --rm frontend npm run tokens:check
```

Tipos de la API (con el backend arriba; haz commit de `frontend/src/api/schema.d.ts`) y tokens de diseño (`design/tokens.css` se genera desde `tokens.json`):

```bash
docker compose run --rm frontend npm run gen:api
docker compose run --rm frontend npm run tokens
```

Migraciones: ver la skill [`crear-migracion`](.agents/skills/crear-migracion/SKILL.md). La lista completa de comandos está en [`AGENTS.md`](AGENTS.md#comandos).

### Pruebas de carga y del chatbot

- **Carga de la búsqueda** (RNF-01, 100 usuarios con k6 sobre unos 10.000 vuelos): se corre con el perfil `carga` de Compose, en una base aparte que no toca la de desarrollo. Procedimiento y resultados en [`docs/pruebas/carga-busqueda.md`](docs/pruebas/carga-busqueda.md).
- **Batería del chatbot** (RNF-29 y RNF-26: 50 preguntas y 20 ataques de manipulación, con dos modelos): la ejecuta `backend/scripts/chatbot/bateria.py` contra el chatbot real y necesita la clave del proveedor. Preguntas, rúbrica y resultados en [`docs/pruebas/chatbot/`](docs/pruebas/chatbot/).
- **Pruebas integrales por iteración**, sin mocks, con el criterio de aceptación de cada historia: [`docs/pruebas/iteracion-1.md`](docs/pruebas/iteracion-1.md) a [`iteracion-4.md`](docs/pruebas/iteracion-4.md).

## Datos de demostración

Para poblar una base con administradores, clientes, vuelos de los próximos 45 días, promociones, compras, reservas y mensajes del muro:

```bash
docker compose run --rm backend uv run python -m scripts.demo.sembrar --contrasena 'Demo2026x'
```

Es idempotente (volver a correrlo no duplica nada). Los usuarios son `adm_valentina`, `adm_andres` y `adm_marcela` (administradores) y `cliente_<nombre><nn>` (clientes, por ejemplo `cliente_laura01`), todos con la misma contraseña, que sale de `--contrasena` o de `DEMO_CONTRASENA`. Si no das ninguna se genera una al azar y queda solo en el archivo de `--credenciales` (permisos 600), nunca en pantalla. En un servidor, usa una contraseña propia y no la publiques.

## Despliegue

`docker-compose.prod.yml` se usa encima del compose de desarrollo: no publica Postgres ni el backend, sirve el frontend compilado con Caddy y obtiene el certificado HTTPS solo. La guía paso a paso (droplet de 2 vCPU y 4 GB, firewall, `.env` de producción, arranque y pruebas de humo) está en [`docs/despliegue.md`](docs/despliegue.md).

## Integración continua

Cada PR corre en GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) con los mismos comandos de `docker compose`: ruff, pytest, eslint, prettier, tsc y vitest. Además falla si `uv.lock` no está al día, si Alembic tiene más de un head, si los modelos tienen cambios sin migración, si `design/tokens.css` no coincide con `tokens.json` o si `frontend/src/api/schema.d.ts` no coincide con el `/openapi.json` del backend.

## Estructura

```text
backend/            FastAPI + SQLAlchemy 2.0 (síncrono) + Alembic
  app/core/         configuración, BD, seguridad, sesión, errores, correo, planificador, adaptador del modelo de lenguaje, fixtures de tests
  app/modules/      un paquete por módulo (router, schemas, service, models, tests)
  alembic/versions/ migraciones
  scripts/          sembrado de carga, batería del chatbot y datos de demostración
frontend/           Vite + React + TypeScript + TanStack Query + Tailwind v4
  src/api/          schema.d.ts (generado) y cliente tipado
  src/components/ui componentes del sistema de diseño (clases sta-*)
  src/mocks/        simulación de la API con MSW (VITE_API_MOCK=true)
design/             tokens, estilos de componentes y fuentes
carga/              script de k6 de la prueba de carga
deploy/             Caddyfile y .env de ejemplo del despliegue
docs/               SRS, historias de usuario, wireframes, contrato de la API, informes de pruebas y guía de despliegue
.agents/skills/     procedimientos para agentes (tomar un issue, crear una migración)
```

Los módulos del backend: `usuarios`, `vuelos` (con promociones), `noticias`, `busqueda`, `carrito`, `reservas` (reserva, compra, sillas y cancelaciones), `monedero`, `checkin`, `muro`, `recomendacion`, `chatbot` y `auditoria`. Cada uno tiene un dueño y solo llama a las funciones públicas de los `service.py` de los demás; la tabla está en [`AGENTS.md`](AGENTS.md#estructura-y-dueños).
