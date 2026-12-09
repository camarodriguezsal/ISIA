# IncidentOps — Semana 3 (MCP, RAG Semántico con `pgvector` y Agentes LangGraph)

**IncidentOps** es un sistema backend en Python gestionado con [`uv`](https://docs.astral.sh/uv/) para la gestión de incidentes de software, triaje agéntico con respaldo determinista, búsqueda semántica y evaluación de acuerdos de nivel de servicio (**SLA**).

En la **Semana 3** de *Ingeniería de Software Asistida por Inteligencia Artificial (ISIA)* el proyecto evoluciona su **Arquitectura Hexagonal** incorporando:
- Un **tercer adaptador primario MCP** (`MCPServer` sobre `stdio`) conectable a **OpenCode**.
- **Memoria semántica** en **PostgreSQL + `pgvector`** con embeddings de **Gemini (`gemini-embedding-001`, 768 dimensiones)** e índice HNSW coseno.
- **Dos agentes en LangGraph (`StateGraph`)** detrás de puertos hexagonales:
  - `LangGraphDuplicateDetector` (*Retrieve + Verify* con cortocircuito sin LLM y *fallback* heurístico).
  - `LangGraphTriageAgent` (recuperación histórica sobre `IncidentSemanticSearchPort` + razonamiento estructurado con Gemini + *fallback* determinista automático a `RuleBasedTriageClassifier`).

---

## Hitos Completados

| Hito | Iniciativa | Especificación |
| :--- | :--- | :--- |
| **H001** | Triaje multi-interfaz (HTTP REST y CLI) | [`specs/001-triage-endpoint-manual.md`](specs/001-triage-endpoint-manual.md) |
| **H002** | Resumen de incidentes activos y filtrado por componente | [`specs/002-active-incidents-summary/`](specs/002-active-incidents-summary/) |
| **H003** | Ciclo de vida persistente, detección de duplicados y auditoría de SLA | [`specs/003-incident-lifecycle-sla/`](specs/003-incident-lifecycle-sla/) |
| **H004** | Persistencia relacional dedicada (PostgreSQL) y runtime en contenedores | [`specs/004-postgres-container-runtime/`](specs/004-postgres-container-runtime/) |
| **H005** | Triaje agéntico en LangGraph con memoria semántica y respaldo determinista | [`specs/005-langgraph-triage-agent/`](specs/005-langgraph-triage-agent/) |

---

## Requisitos e Instalación

- **Python 3.10+** y **[`uv`](https://docs.astral.sh/uv/)**.
- **Docker** y **Docker Compose** (para `pgvector/pgvector:pg16`).
- **OpenCode** y una clave gratuita de **Google AI Studio (`GEMINI_API_KEY`)** para las pruebas en vivo vía MCP.

```bash
cd week-3/starter-project
uv sync
```

---

## Arquitectura Hexagonal

Fronteras de importación verificadas estáticamente mediante `ruff` (`src/domain/ruff.toml`, `src/application/ruff.toml`, `src/adapters/inbound/ruff.toml`):

```text
src/
├── domain/                              # Dominio puro y determinista (100% stdlib)
│   ├── models.py                        # Incident, TriageResult, SimilarIncidentMatch, DuplicateDetectionResult
│   ├── sla_calculator.py                # Cálculo determinista de SLA
│   └── triage_rules.py                  # Motor determinista de triaje (baseline y fallback)
├── application/                         # Casos de uso y puertos (100% stdlib)
│   ├── ports.py                         # IncidentRepositoryPort, IncidentSemanticSearchPort,
│   │                                    # DuplicateDetectorPort, TriageClassifierPort
│   └── services.py                      # IncidentService
└── adapters/
    ├── inbound/                         # Adaptadores primarios
    │   ├── api/                         # API REST con FastAPI (app.py, schemas.py)
    │   ├── cli.py                       # CLI con Typer
    │   └── mcp_server.py                # Servidor MCP (MCPServer sobre stdio, logs a sys.stderr)
    └── outbound/                        # Adaptadores secundarios
        ├── sqlite_repository.py
        ├── postgres_repository.py
        ├── pgvector_semantic_store.py   # pgvector + gemini-embedding-001 (HNSW coseno)
        ├── langgraph_duplicate_detector.py
        ├── langgraph_triage_agent.py
        └── factory.py                   # Composition root vía DATABASE_URL y GEMINI_API_KEY
```

---

## Configuración y Ejecución en Vivo (MCP + `pgvector` + Gemini)

1. Copia la plantilla de variables de entorno (`.env` está ignorado por `.gitignore`):
   ```bash
   cp .env.example .env
   ```
   Completa `GEMINI_API_KEY` en `.env`.

2. Carga el entorno y levanta PostgreSQL con `pgvector`:
   ```bash
   set -a; source .env; set +a
   docker compose up -d db
   docker compose ps
   ```

3. Conecta **OpenCode** al servidor MCP local configurado en [`opencode.json`](opencode.json):
   ```bash
   opencode
   ```
   Dentro de OpenCode, ejecuta `/mcp` para confirmar `incidentops` en estado `connected` con sus 6 herramientas:
   - `triage_incident`
   - `create_incident`
   - `get_active_incidents_summary`
   - `evaluate_incident_sla`
   - `check_health`
   - `search_similar_incidents`

4. Prueba de *fallback* determinista sin clave de Gemini:
   ```bash
   env -u GEMINI_API_KEY uv run python -m src.adapters.inbound.cli triage \
     --incident-id INC-3306 \
     --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta."
   ```

---

## Calidad, Fronteras y Pruebas (100% Offline)

```bash
# Verificar fronteras hexagonales y reglas estáticas con Ruff
uv run ruff check src/

# Ejecutar suite completa (50 pruebas BDD y unitarias 100% offline)
uv run pytest -v

# Validar configuración de Docker Compose
docker compose config -q && echo "Compose OK"
```

---

## Gobernanza y Evidencia

- **Roadmap**: [`docs/ROADMAP.md`](docs/ROADMAP.md)
- **Constitución técnica**: [`.specify/memory/constitution.md`](.specify/memory/constitution.md) (v1.1.0) y [`docs/constitution.md`](docs/constitution.md)
- **ADRs**:
  - [`docs/adr/002-calculo-sla-horario-habil.md`](docs/adr/002-calculo-sla-horario-habil.md)
  - [`docs/adr/003-arquitectura-hexagonal.md`](docs/adr/003-arquitectura-hexagonal.md)
  - [`docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md`](docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md)
  - [`docs/adr/005-agente-triaje-langgraph-con-fallback.md`](docs/adr/005-agente-triaje-langgraph-con-fallback.md)
- **Bitácora de Semana 3**: [`TRIAGE_AGENT_LOG.md`](TRIAGE_AGENT_LOG.md)
