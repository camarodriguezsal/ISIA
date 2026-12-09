# IncidentOps — Semana 4 (Evaluación Sistemática de Agentes con MLflow 3: Graders & Evals)

**IncidentOps** es un sistema backend en Python gestionado con [`uv`](https://docs.astral.sh/uv/) para la gestión de incidentes de software, triaje agéntico con respaldo determinista, búsqueda semántica con `pgvector` y evaluación de acuerdos de nivel de servicio (**SLA**).

En la **Semana 4** de *Ingeniería de Software Asistida por Inteligencia Artificial (ISIA)* se incorpora una **plataforma de evaluación sistemática autohospedada con MLflow 3** completamente aislada del núcleo hexagonal (`evals/` + perfil Docker `profiles: ["eval"]`), combinando *scorers* deterministas (`@scorer`) y evaluadores *LLM-as-a-Judge* (`make_judge`) para comparar cuantitativamente los *baselines* deterministas frente a `LangGraphDuplicateDetector` y `LangGraphTriageAgent`.

---

## Hitos Completados

| Hito | Iniciativa | Especificación |
| :--- | :--- | :--- |
| **H001** | Triaje multi-interfaz (HTTP REST y CLI) | [`specs/001-triage-endpoint-manual.md`](specs/001-triage-endpoint-manual.md) |
| **H002** | Resumen de incidentes activos y filtrado por componente | [`specs/002-active-incidents-summary/`](specs/002-active-incidents-summary/) |
| **H003** | Ciclo de vida persistente, detección de duplicados y auditoría de SLA | [`specs/003-incident-lifecycle-sla/`](specs/003-incident-lifecycle-sla/) |
| **H004** | Persistencia relacional dedicada (PostgreSQL) y runtime en contenedores | [`specs/004-postgres-container-runtime/`](specs/004-postgres-container-runtime/) |
| **H005** | Triaje agéntico en LangGraph con memoria semántica y respaldo determinista | [`specs/005-langgraph-triage-agent/`](specs/005-langgraph-triage-agent/) |
| **H006** | Evaluación sistemática de agentes (*Graders & Evals*) con MLflow 3 autohospedado | [`specs/006-triage-agent-evals/`](specs/006-triage-agent-evals/) |

---

## Requisitos e Instalación

- **Python 3.10+** y **[`uv`](https://docs.astral.sh/uv/)**.
- **Docker** y **Docker Compose** (`db-eval` en `:5433` y `mlflow` en `:5000` bajo `profiles: ["eval"]`).
- **Google AI Studio (`GEMINI_API_KEY`)** configurada únicamente en `.env` (ignorado por Git).

```bash
cd week-4/starter-project
uv sync
```

---

## Arquitectura de Evaluación Aislada (`evals/`)

Todo el código de evaluación reside fuera de `src/`, manteniendo `mlflow` prohibido estáticamente por Ruff (`TID251`) en `src/domain/`, `src/application/` y `src/adapters/inbound/`:

```text
evals/
├── seed_corpus.py                  # Guarda EVAL_DATABASE_URL (*_eval != DATABASE_URL) + siembra de 8 incidentes canónicos
├── datasets/
│   ├── dedup_golden.json           # 8 casos balanceados en 4 categorías (DEDUP-01..08)
│   └── triage_golden.json          # 10 casos cubriendo P0–P3 y los 4 equipos (TRIAGE-01..10)
├── scorers/
│   ├── dedup_scorers.py            # duplicate_decision_exact, short_circuit_strategy, dedup_rationale_groundedness
│   └── triage_scorers.py           # severity_exact_match, team_exact_match, domain_contract_and_strategy, triage_rationale_quality
├── run_dedup_eval.py               # dedup_heuristic_baseline vs. dedup_langgraph_agent (incidentops-dedup-evals)
├── run_triage_eval.py              # triage_rules_baseline vs. triage_langgraph_agent (incidentops-triage-evals)
└── inspect_eval.py                 # Inspector CLI / Markdown de experimentos y trazas MLflow 3
```

---

## Ejecución de Evaluaciones en Vivo (MLflow 3 + `db-eval`)

1. Prepara `.env` desde la plantilla (sin subir secretos a Git):
   ```bash
   cp .env.example .env
   ```

2. Levanta únicamente el entorno de evaluación aislado (`db-eval` + `mlflow`):
   ```bash
   docker compose --profile eval up -d db-eval mlflow
   docker compose --profile eval ps
   ```

3. Siembra el corpus aislado y ejecuta ambas suites comparativas:
   ```bash
   uv run --env-file .env python -m evals.seed_corpus
   uv run --env-file .env python -m evals.run_dedup_eval
   uv run --env-file .env python -m evals.run_triage_eval
   ```
   *(Soporta `--skip-judge` para corridas rápidas solo deterministas).*

4. Inspecciona resultados en la UI web (`http://localhost:5000`) o por consola:
   ```bash
   uv run --env-file .env python -m evals.inspect_eval --experiment incidentops-dedup-evals
   uv run --env-file .env python -m evals.inspect_eval --experiment incidentops-triage-evals --run-name triage_langgraph_agent
   ```

---

## Calidad, Fronteras y Pruebas (100% Offline)

```bash
# Verificar fronteras hexagonales (incluyendo bloqueo de mlflow en src/)
uv run ruff check src/ evals/ tests/

# Ejecutar suite completa (63 pruebas BDD y unitarias 100% offline)
uv run pytest -v

# Validar Docker Compose con perfil eval
docker compose --profile eval config -q && echo "Compose OK"
```

---

## Gobernanza y Evidencia

- **Roadmap**: [`docs/ROADMAP.md`](docs/ROADMAP.md)
- **Constitución técnica**: [`.specify/memory/constitution.md`](.specify/memory/constitution.md) (`v1.2.0`)
- **ADRs**:
  - [`docs/adr/002-calculo-sla-horario-habil.md`](docs/adr/002-calculo-sla-horario-habil.md)
  - [`docs/adr/003-arquitectura-hexagonal.md`](docs/adr/003-arquitectura-hexagonal.md)
  - [`docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md`](docs/adr/004-persistencia-postgresql-y-runtime-contenedores.md)
  - [`docs/adr/005-agente-triaje-langgraph-con-fallback.md`](docs/adr/005-agente-triaje-langgraph-con-fallback.md)
  - [`docs/adr/006-plataforma-evaluacion-agentes-mlflow.md`](docs/adr/006-plataforma-evaluacion-agentes-mlflow.md)
- **Bitácora de Evaluación Semana 4**: [`EVALS_LOG.md`](EVALS_LOG.md)
