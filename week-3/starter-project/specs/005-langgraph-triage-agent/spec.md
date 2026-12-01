# Feature Specification: Agente de Triaje en LangGraph con Recuperación Semántica y Fallback Determinista

**Feature Branch**: `005-langgraph-triage-agent`
**Created**: 2026-12-01
**Status**: Approved
**Governance**: Hito `H005` (`docs/ROADMAP.md`), `ADR-005` (`docs/adr/005-agente-triaje-langgraph-con-fallback.md`), `.specify/memory/constitution.md` v1.1.0.

## Requerimiento de Negocio

> "Cuando llegue un reporte de incidente (ya sea para triaje directo o para registro completo), queremos que el sistema entienda el problema real incluso si no usa palabras clave literales, consulte incidentes pasados parecidos como referencia de contexto y nunca deje de responder aunque falle el servicio de IA."

## Reglas Clarificadas (Contratos y Restricciones)

1. **Campos enriquecidos en `TriageResult` y respuestas HTTP/CLI/MCP**:
   - Se agregan `strategy: str = "heuristic"` (valores esperados: `"langgraph_agent"`, `"heuristic_fallback"` o `"heuristic"`) y `similar_incident_ids: tuple[str, ...] = ()` (serializada como `list[str]` en JSON, máximo 3 IDs).
   - En creación de incidentes (`CreateIncidentResult`, `IncidentCreatedResponse`, CLI `create` y MCP `create_incident`) se exponen `triage_strategy: str` y `similar_incident_ids: list[str]`.
   - **Compatibilidad hacia atrás**: todos los contratos y pruebas de la Semana 2 y de la Práctica Guiada de la Semana 3 siguen pasando sin modificaciones incompatibles.
2. **Recuperación semántica como herramienta de contexto (sin playbooks externos)**:
   - Antes de clasificar, el agente consulta `IncidentSemanticSearchPort.search_similar(query_text=raw_text, limit=3, only_open=False, min_similarity=0.45)` mediante el nodo `retrieve_similar_incidents` para tomar consistencia con el historial (abiertos y resueltos).
   - Si la búsqueda semántica retorna vacío o lanza excepción (o no hay store configurado), el agente continúa clasificando igualmente con el texto del reporte sin abortar.
3. **Regla estricta de *Fallback* Determinista**:
   - Si falta `GEMINI_API_KEY`, el proveedor retorna error/timeout, o el grafo produce un resultado fuera de los literales válidos (`SeverityLevel`, `TeamName`), `LangGraphTriageAgent` invoca automáticamente a `RuleBasedTriageClassifier` (`classify_incident_report`) y retorna `strategy="heuristic_fallback"`.
4. **Validación de entradas**:
   - `incident_id` o `raw_text` vacíos o con solo espacios se rechazan antes de invocar al agente o al almacenamiento (`422` en API REST, `exit 1` en CLI, `ValueError` controlado en MCP).

---

## Escenarios de Aceptación BDD (`Given / When / Then`)

### Escenario 1: Triaje agéntico de reporte parafraseado
- **Given** un `IncidentService` configurado con `LangGraphTriageAgent` activo (con credenciales/LLM disponibles) y un reporte de caída total de cobros en checkout que **no** contiene las palabras `"502"` ni `"urgente"`.
- **When** se invoca `triage_incident(incident_id, raw_text)`.
- **Then** el sistema retorna `severity="P0"`, `component="payments-gateway"`, `recommended_team="Backend-Core"` y `strategy="langgraph_agent"`.

### Escenario 2: Enriquecimiento con incidentes históricos similares
- **Given** incidentes previos similares indexados en `IncidentSemanticSearchPort` (incluyendo abiertos y resueltos).
- **When** llega un nuevo reporte relacionado y se ejecuta el triaje agéntico.
- **Then** el nodo `retrieve_similar_incidents` consulta el historial (`only_open=False`, `limit=3`, `min_similarity=0.45`), pasa ese contexto al nodo `reason_triage` y retorna los IDs recuperados en `similar_incident_ids` (máximo 3) coherentes con la clasificación.

### Escenario 3: Fallback automático ante fallo, salida inválida o ausencia de credenciales
- **Given** que el proveedor LLM lanza una excepción/timeout, devuelve valores fuera de `SeverityLevel`/`TeamName`, o `GEMINI_API_KEY` está ausente.
- **When** se invoca el triaje sobre un reporte válido.
- **Then** `LangGraphTriageAgent` degrada silenciosamente hacia `RuleBasedTriageClassifier` (`classify_incident_report`), nunca falla ni propaga la excepción del LLM, y retorna un `TriageResult` válido con `strategy="heuristic_fallback"`.

### Escenario 4: Rechazo de entradas vacías o inválidas antes del agente
- **Given** un `incident_id` o `raw_text` vacío o compuesto únicamente por espacios en blanco.
- **When** se solicita el triaje desde API REST, CLI o MCP.
- **Then** la validación en `IncidentService` rechaza la solicitud antes de invocar al agente o al almacenamiento (`422` en HTTP, código de salida `1` en CLI y `ValueError` en MCP).

### Escenario 5: Paridad multi-adaptador (REST, CLI y MCP)
- **Given** el mismo `IncidentService` inyectado con `LangGraphTriageAgent` y un store semántico con historial.
- **When** se invocan `POST /api/v1/incidents/triage`, `POST /api/v1/incidents`, el comando CLI `triage` y las herramientas MCP `triage_incident` y `create_incident`.
- **Then** todos los adaptadores invocan la misma lógica de aplicación sin duplicación y exponen `strategy` (`triage_strategy` en creación) y `similar_incident_ids` con paridad estructural.
