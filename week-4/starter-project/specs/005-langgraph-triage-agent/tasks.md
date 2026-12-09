# Tasks: `005-langgraph-triage-agent`

## Fase 1 — Gobernanza y Contratos de Dominio/Aplicación
- [x] T001 Agregar Hito `H005` en `docs/ROADMAP.md`
- [x] T002 Redactar `docs/adr/005-agente-triaje-langgraph-con-fallback.md` en formato MADR con diagrama Mermaid estructural
- [x] T003 Enmendar `.specify/memory/constitution.md` con las reglas de `ADR-005` (v1.1.0)
- [x] T004 Extender `TriageResult` en `src/domain/models.py` con `strategy` y `similar_incident_ids` (valores por defecto compatibles)
- [x] T005 Definir `TriageClassifierPort` en `src/application/ports.py` e inyectarlo en `IncidentService` (`src/application/services.py`)

## Fase 2 — Adaptador de Salida LangGraph y Composición
- [x] T006 Implementar `RuleBasedTriageClassifier` y `LangGraphTriageAgent` (`retrieve_similar_incidents` -> `reason_triage` -> `fallback_rule_based`) en `src/adapters/outbound/langgraph_triage_agent.py`
- [x] T007 Actualizar `create_incident_service()` en `src/adapters/outbound/factory.py` para inyectar `LangGraphTriageAgent` cuando exista `GEMINI_API_KEY` y `RuleBasedTriageClassifier` como respaldo

## Fase 3 — Paridad en Adaptadores Primarios (REST, CLI y MCP)
- [x] T008 Actualizar `src/adapters/inbound/api/schemas.py` y `src/adapters/inbound/api/app.py` para exponer `strategy` / `triage_strategy` y `similar_incident_ids`
- [x] T009 Actualizar `src/adapters/inbound/cli.py` para delegar en `create_incident_service()` y serializar los nuevos campos en JSON
- [x] T010 Actualizar `src/adapters/inbound/mcp_server.py` (`triage_incident` y `create_incident`) con nuevos campos y docstrings detallados

## Fase 4 — Verificación BDD Offline y Calidad Estática
- [x] T011 Implementar los 5 escenarios BDD 100% offline en `tests/test_spec_005_triage_agent.py`
- [x] T012 Verificar `uv run ruff check src/` (*All checks passed!*) y `uv run pytest -v` (100% `PASSED`)
