# IncidentOps — Semana 2 (SDD, Arquitectura Hexagonal y Contenedores)

**IncidentOps** es un sistema backend en Python gestionado con [`uv`](https://docs.astral.sh/uv/) para la gestión de incidentes de software, triaje determinista, detección de duplicados y evaluación de acuerdos de nivel de servicio (**SLA**).

En la **Semana 2** de *Ingeniería de Software Asistida por Inteligencia Artificial (ISIA)* el proyecto evolucionó mediante **Spec-Driven Development (SDD)** hacia una **Arquitectura Hexagonal (Puertos y Adaptadores)** con soporte multi-interfaz (**FastAPI** + **Typer CLI**), persistencia dual (**SQLite** / **PostgreSQL 16**) y ejecución reproducible en contenedores (**Docker Compose**).

---

## Hitos Completados

| Hito | Iniciativa | Especificación |
| :--- | :--- | :--- |
| **H001** | Triaje multi-interfaz (HTTP REST y CLI) | [`specs/001-triage-endpoint-manual.md`](specs/001-triage-endpoint-manual.md) |
| **H002** | Resumen de incidentes activos y filtrado por componente | [`specs/002-active-incidents-summary/`](specs/002-active-incidents-summary/) |
| **H003** | Ciclo de vida persistente, detección de duplicados y auditoría de SLA | [`specs/003-incident-lifecycle-sla/`](specs/003-incident-lifecycle-sla/) |
| **H004** | Persistencia relacional dedicada (PostgreSQL) y runtime en contenedores | [`specs/004-postgres-container-runtime/`](specs/004-postgres-container-runtime/) |

---

## Requisitos e Instalación

- **Python 3.10+** y **[`uv`](https://docs.astral.sh/uv/)**.
- **Docker** y **Docker Compose** (para el runtime con PostgreSQL 16).

Desde la carpeta del proyecto:

```bash
cd week-2/starter-project
uv sync
```

---

## Arquitectura del Proyecto

El proyecto sigue **Arquitectura Hexagonal** con fronteras de importación verificadas estáticamente mediante `ruff` (`src/domain/ruff.toml`, `src/application/ruff.toml`, `src/adapters/inbound/ruff.toml`):

```text
src/
├── domain/                  # Dominio puro y determinista (solo stdlib)
│   ├── models.py            # Entidades y contratos de dominio
│   ├── sla_calculator.py    # Cálculo de SLA (24/7 para P0/P1, horario hábil para P2/P3)
│   └── triage_rules.py      # Motor determinista de triaje y enrutamiento
├── application/             # Casos de uso y puertos (solo stdlib)
│   ├── ports.py             # IncidentRepositoryPort
│   └── services.py          # IncidentService
└── adapters/
    ├── inbound/             # Adaptadores primarios
    │   ├── api/             # API REST con FastAPI (app.py, schemas.py)
    │   └── cli.py           # CLI con Typer
    └── outbound/            # Adaptadores secundarios
        ├── sqlite_repository.py
        ├── postgres_repository.py
        └── factory.py       # Selección por DATABASE_URL
```

---

## Uso

Todos los comandos se ejecutan desde `week-2/starter-project/` con `uv run`:

### 1. API REST (FastAPI)

```bash
uv run uvicorn src.adapters.inbound.api.app:app --reload
```

Endpoints disponibles:
- `GET /health` — Verificación real de conectividad con la base de datos (`SELECT 1`).
- `POST /api/v1/incidents/triage` — Triaje determinista sin persistencia.
- `GET /api/v1/incidents/summary` — Resumen de incidentes activos (filtros opcionales: `component`, `reference_time`).
- `POST /api/v1/incidents` — Registro persistente de incidente con triaje y detección de duplicados abiertos.
- `GET /api/v1/incidents/{incident_id}/sla` — Auditoría determinista de SLA para un incidente persistido.

### 2. Interfaz de Línea de Comandos (Typer CLI)

```bash
# Triaje determinista sin persistencia
uv run python -m src.adapters.inbound.cli triage \
  --incident-id INC-1001 \
  --raw-text "HTTP 502 Bad Gateway en pasarela de pagos"

# Crear incidente persistente
uv run python -m src.adapters.inbound.cli create \
  --title "Error 502 en pagos" \
  --raw-text "URGENTE: HTTP 502 Bad Gateway en pasarela de pagos"

# Resumen de incidentes activos
uv run python -m src.adapters.inbound.cli summary

# Evaluar SLA de un incidente
uv run python -m src.adapters.inbound.cli sla --incident-id INC-1001

# Verificar salud de la base de datos
uv run python -m src.adapters.inbound.cli health
```

### 3. Runtime en Contenedores (PostgreSQL 16 + API)

```bash
docker compose up -d --build
docker compose ps
```

La API queda disponible en `http://localhost:8000` (configurable con `API_PORT`) conectada al servicio `db` (`postgres:16-alpine`).

---

## Calidad, Fronteras y Pruebas

```bash
# Verificar reglas de estilo y fronteras hexagonales con Ruff
uv run ruff check src/

# Ejecutar suite completa de pruebas BDD (Specs 001–004)
uv run pytest -v

# Validar configuración de Docker Compose
docker compose config -q && echo "Compose OK"
```

---

## Gobernanza y Documentación

- **Roadmap**: [`docs/ROADMAP.md`](docs/ROADMAP.md)
- **Constitución técnica**: [`docs/constitution.md`](docs/constitution.md) y [`.specify/memory/constitution.md`](.specify/memory/constitution.md)
- **ADRs**:
  - [`docs/adr/002-calculo-sla-horario-habil.md`](docs/adr/002-calculo-sla-horario-habil.md)
  - [`docs/adr/003-arquitectura-hexagonal.md`](docs/adr/003-arquitectura-hexagonal.md)
  - [`docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md`](docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md)
- **Bitácora SDD**: [`SDD_LOG.md`](SDD_LOG.md)
