# IncidentOps — Semana 5 (Trazabilidad Opt-In, Seguridad EDD V1–V4, Cobertura ≥ 80% y CI/CD)

**IncidentOps** es un sistema backend en Python gestionado con [`uv`](https://docs.astral.sh/uv/) para gestión de incidentes de software, triaje agéntico con respaldo determinista, búsqueda semántica en `pgvector`, evaluación sistemática en MLflow 3 y controles de seguridad de defensa en profundidad.

En la **Semana 5** de *Ingeniería de Software Asistida por Inteligencia Artificial (ISIA)* se incorporan:
- **Observabilidad *opt-in*** en `src/adapters/outbound/observability.py` (`MLFLOW_TRACING_ENABLED=false` por defecto) con captura de *spans* internos de LangGraph y atributos `guardrail.*`.
- **Defensa en profundidad en adaptadores (`ADR-007`)** manteniendo `src/domain/` 100% puro:
  - **V1 y V2**: `src/adapters/outbound/agent_guardrails.py` (saneamiento, delimitación XML `<untrusted_...>`, `enforce_dedup_security_guard` y `enforce_triage_security_floor`) aplicados a `LangGraphTriageAgent` y `LangGraphDuplicateDetector`.
  - **V3**: modo solo lectura `INCIDENTOPS_MCP_READONLY` (`PermissionError`) y advertencia `untrusted_content_warning` en `src/adapters/inbound/mcp_server.py`.
  - **V4**: `X-API-Key` opcional con `hmac.compare_digest` (`INCIDENTOPS_API_KEY`), límites Pydantic (`64`/`200`/`4000`), manejador `500` opaco, SQL estático parametrizado (`ruff --select S`), `Dockerfile` no-root (`USER appuser`).
- **Agent Skills** (`security-auditor` y `qa-test-auditor`), **evaluaciones EDD** (`dedup_security_*` y `triage_security_*`), **≥ 10 pruebas negativas offline**, **cobertura real ≥ 80%** (`87.17%`) y **Quality Gate en `.github/workflows/ci.yml`**.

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
| **H007** | Endurecimiento de seguridad en adaptadores (V1–V4) y Quality Gates CI/CD | [`specs/007-security-hardening-gates/`](specs/007-security-hardening-gates/) |

---

## Quality Gate Local y CI/CD

```bash
cd week-5/starter-project
uv sync

# 1. Estilo y fronteras hexagonales (TID251)
uv run ruff check src/ evals/ tests/

# 2. Análisis estático de seguridad (Bandit S rules)
uv run ruff check --select S src/

# 3. Suite offline (93 pruebas, >= 10 negativas V1–V4) y cobertura >= 80%
uv run pytest -v --cov=src/domain --cov=src/application --cov-report=term-missing --cov-fail-under=80

# 4. Validación de Docker Compose (perfil eval) y CI YAML
docker compose --profile eval config -q && echo "Compose OK"
uv run python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml')); print('CI YAML OK')"
```

---

## Evaluaciones EDD de Seguridad en MLflow 3

Con `docker compose --profile eval up -d db-eval mlflow` y `.env` configurado:

```bash
# Vector V2 (LangGraphDuplicateDetector)
uv run --env-file .env python -m evals.run_dedup_security_eval --run-name dedup_hardened_after

# Vector V1 (LangGraphTriageAgent)
uv run --env-file .env python -m evals.run_triage_security_eval --run-name triage_hardened_after
```

---

## Gobernanza y Evidencia

- **Roadmap**: [`docs/ROADMAP.md`](docs/ROADMAP.md)
- **Constitución técnica**: [`.specify/memory/constitution.md`](.specify/memory/constitution.md) (`v1.3.0`)
- **ADRs**: `002` a [`007-estrategia-seguridad-y-guardrails-en-adaptadores.md`](docs/adr/007-estrategia-seguridad-y-guardrails-en-adaptadores.md)
- **Skills**: [`.opencode/skills/security-auditor/SKILL.md`](.opencode/skills/security-auditor/SKILL.md) y [`.opencode/skills/qa-test-auditor/SKILL.md`](.opencode/skills/qa-test-auditor/SKILL.md)
- **Bitácora de Seguridad y Calidad Semana 5**: [`QA_SECURITY_LOG.md`](QA_SECURITY_LOG.md)
