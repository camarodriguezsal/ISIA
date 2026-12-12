# Tasks: `007-security-hardening-gates`

## Fase 1 — Observabilidad, Skills y Fase RED (V1, V2, V3)
- [x] T001 Implementar `src/adapters/outbound/observability.py` y conectarlo en `factory.py`, `LangGraphDuplicateDetector` y `LangGraphTriageAgent`
- [x] T002 Crear `.opencode/skills/security-auditor/SKILL.md` y `.opencode/skills/qa-test-auditor/SKILL.md`
- [x] T003 Crear suites adversarias EDD V2 (`dedup_security_*`) y V1 (`triage_security_*`) y ejecutar corridas RED (`dedup_vulnerable_before`, `triage_vulnerable_before`) en MLflow
- [x] T004 Crear pruebas negativas iniciales RED para V3 en `tests/test_week5_security_edd.py` y confirmar fallos RED

## Fase 2 — Gobernanza Causal (`007`) y Remediación GREEN (V1–V4)
- [x] T005 Agregar Hito `H007` en `docs/ROADMAP.md`, redactar `docs/adr/007-estrategia-seguridad-y-guardrails-en-adaptadores.md` y enmendar `.specify/memory/constitution.md` (v1.3.0)
- [x] T006 Implementar `src/adapters/outbound/agent_guardrails.py` y endurecer `langgraph_duplicate_detector.py` (V2) y `langgraph_triage_agent.py` (V1)
- [x] T007 Endurecer `src/adapters/inbound/mcp_server.py` (V3: `INCIDENTOPS_MCP_READONLY` + `UNTRUSTED_CONTENT_WARNING`)
- [x] T008 Endurecer `src/adapters/inbound/api/{schemas,app}.py`, `Dockerfile` (`USER appuser`), `docker-compose.yml`, `.env.example` y corregir `ruff --select S src/` (`S608` en `pgvector_semantic_store.py`)
- [x] T009 Re-ejecutar corridas GREEN (`dedup_hardened_after`, `triage_hardened_after`) en MLflow y comparar Antes vs. Después

## Fase 3 — Cobertura >= 80%, >= 10 Pruebas Negativas, CI y Bitácora
- [x] T010 Completar `tests/test_week5_security_edd.py`, `tests/test_week5_quality_coverage.py` y `tests/test_week5_spec_007.py` (>= 10 pruebas negativas + cobertura >= 80%)
- [x] T011 Crear `.github/workflows/ci.yml` y validar localmente todo el Quality Gate
- [x] T012 Diligenciar `QA_SECURITY_LOG.md` y actualizar `README.md`
