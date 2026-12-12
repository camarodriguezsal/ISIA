# Implementation Plan: `005-langgraph-triage-agent`

**Spec**: `specs/005-langgraph-triage-agent/spec.md`
**ADR**: `docs/adr/005-agente-triaje-langgraph-con-fallback.md`
**Constitution**: `.specify/memory/constitution.md` (v1.1.0)

## Arquitectura y Cambios por Capa

1. **Dominio (`src/domain/models.py`) — 100% stdlib**:
   - Extender `TriageResult` con valores por defecto compatibles hacia atrás:
     - `strategy: str = "heuristic"`
     - `similar_incident_ids: tuple[str, ...] = ()`
   - Mantener `src/domain/triage_rules.py` intacto como motor determinista de línea base y *fallback*.

2. **Aplicación (`src/application/ports.py`, `src/application/services.py`) — 100% stdlib**:
   - Definir `TriageClassifierPort(Protocol)` con `@runtime_checkable` y método `classify(incident_id: str, raw_text: str) -> TriageResult`.
   - Inyectar `triage_classifier: Optional[TriageClassifierPort] = None` en `IncidentService.__init__`.
   - Usar `triage_classifier.classify(...)` si está inyectado (o `classify_incident_report(...)` si es `None`) tanto en `triage_incident` como en `create_incident`.
   - Agregar `triage_strategy: str = "heuristic"` y `similar_incident_ids: list[str] = field(default_factory=list)` a `CreateIncidentResult`.

3. **Adaptadores de Salida (`src/adapters/outbound/langgraph_triage_agent.py`, `src/adapters/outbound/factory.py`)**:
   - `RuleBasedTriageClassifier`: envuelve `classify_incident_report`, retornando `strategy="heuristic_fallback"` (configurable).
   - `LangGraphTriageAgent`: grafo `StateGraph` de LangGraph con 3 nodos y aristas condicionales:
     1. `retrieve_similar_incidents`: consulta opcional a `IncidentSemanticSearchPort.search_similar(raw_text, limit=3, only_open=False, min_similarity=0.45)` (si falla o no hay store, continúa con `[]` sin abortar).
     2. `reason_triage`: invoca `ChatGoogleGenerativeAI.with_structured_output(TriageAgentOutput)` con prompt estructurado de severidades `P0`–`P3`, componentes y equipos válidos; valida estrictamente `SeverityLevel` y `TeamName`. Si hay excepción, falta `GEMINI_API_KEY` o valores inválidos, enruta a `fallback_rule_based`.
     3. `fallback_rule_based`: invoca `RuleBasedTriageClassifier` retornando `strategy="heuristic_fallback"`.
   - Actualizar `create_incident_service()` en `factory.py` para inyectar `LangGraphTriageAgent` cuando exista `GEMINI_API_KEY` (y `RuleBasedTriageClassifier` cuando falte).

4. **Adaptadores Primarios (`src/adapters/inbound/`)**:
   - `api/schemas.py` y `api/app.py`: exponer `strategy` y `similar_incident_ids` en `TriageResponse`; exponer `triage_strategy` y `similar_incident_ids` en `IncidentCreatedResponse`; usar `create_incident_service()` como composition root en `create_app()`.
   - `cli.py`: usar `create_incident_service()` en `triage` y `create`, serializando `similar_incident_ids` como `list[str]` en JSON.
   - `mcp_server.py`: serializar `similar_incident_ids` como `list[str]` en `triage_incident` y `create_incident`, y actualizar sus docstrings verbosos documentando `strategy`/`triage_strategy`, `similar_incident_ids`, memoria semántica y *fallback* determinista.

5. **Verificación (`tests/test_spec_005_triage_agent.py`)**:
   - Implementar los 5 escenarios BDD 100% offline con doble en memoria de `IncidentSemanticSearchPort` y LLM falso determinista.
   - Verificar `uv run ruff check src/` (0 errores) y `uv run pytest -v` (100% `PASSED`).
