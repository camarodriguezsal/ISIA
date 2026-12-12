# Implementation Plan: `007-security-hardening-gates`

**Spec**: `specs/007-security-hardening-gates/spec.md`
**ADR**: `docs/adr/007-estrategia-seguridad-y-guardrails-en-adaptadores.md`
**Constitution**: `.specify/memory/constitution.md` (v1.3.0)

## Cambios por Componente (Manteniendo `src/domain/` 100% Intacto)

1. **Observabilidad y Guardrails (`src/adapters/outbound/`)**:
   - `observability.py`: `is_mlflow_tracing_enabled`, `configure_mlflow_tracing`, `record_trace_attributes`.
   - `agent_guardrails.py`: `GuardrailAssessment`, `inspect_and_sanitize_text`, `wrap_untrusted_xml`, `sanitize_similar_matches`, `enforce_dedup_security_guard`, `enforce_triage_security_floor`.
   - `langgraph_duplicate_detector.py` (V2): delimitación XML, `SystemMessage` + `HumanMessage`, `enforce_dedup_security_guard`, `record_trace_attributes` en cortocircuito y verificación.
   - `langgraph_triage_agent.py` (V1): delimitación XML, `SystemMessage` + `HumanMessage`, `enforce_triage_security_floor`, `record_trace_attributes`.
   - `pgvector_semantic_store.py` (V4 / Ruff `S608`): reemplazar SQL construido con f-strings por consultas SQL estáticas parametrizadas.

2. **Fronteras Primarias (`src/adapters/inbound/`)**:
   - `mcp_server.py` (V3): `UNTRUSTED_CONTENT_WARNING`, `is_mcp_readonly_enabled()` (`INCIDENTOPS_MCP_READONLY`), `PermissionError` en `create_incident`, advertencia en `get_active_incidents_summary` y `search_similar_incidents`.
   - `api/schemas.py` y `api/app.py` (V4): `max_length` (`64`, `200`, `4000`), `_verify_optional_api_key` con `hmac.compare_digest` (`INCIDENTOPS_API_KEY`), `@application.exception_handler(Exception)` devolviendo `500` genérico.

3. **Contenedores, Configuración y CI**:
   - `Dockerfile`: usuario sin privilegios `appuser` y `USER appuser`.
   - `docker-compose.yml` y `.env.example`: propagar `INCIDENTOPS_API_KEY`, `MLFLOW_TRACING_ENABLED` e `INCIDENTOPS_MCP_READONLY`.
   - `.github/workflows/ci.yml`: `uv sync`, `ruff check src/ evals/ tests/`, `ruff check --select S src/`, `pytest --cov=src/domain --cov=src/application --cov-fail-under=80`, `docker compose --profile eval config -q`.

4. **Evaluaciones EDD, Pruebas Negativas y Cobertura**:
   - `evals/datasets/{dedup,triage}_security_adversarial.json`, `evals/scorers/{dedup,triage}_security_scorers.py`, `evals/run_{dedup,triage}_security_eval.py`.
   - `tests/test_week5_security_edd.py`, `tests/test_week5_quality_coverage.py`, `tests/test_week5_spec_007.py` (`>= 10` pruebas negativas + cobertura `>= 80%`).
   - `QA_SECURITY_LOG.md` y `README.md`.
