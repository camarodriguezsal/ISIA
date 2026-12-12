# Bitácora de Agentes, RAG Semántico y MCP — Semana 3 (`TRIAGE_AGENT_LOG.md`)

**Estudiante(s)**: `Camilo Rodriguez`
**Fecha**: `2026-12-01`
**Modelo Gemini Utilizado (`GEMINI_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-embedding-001`

---

## 1. Comparación Empírica: Reglas Deterministas vs. Agente LangGraph de Triaje (Casos 1–6 vía MCP)

| Caso | Descripción Resumida | Clasificación Esperada | Salida `triage_rules.py` (Heurística) | Salida `LangGraphTriageAgent` (vía MCP) | `strategy` & `similar_incident_ids` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | 502 gateway de pagos (`INC-3301`) | `P0` / `payments-gateway` / `Backend-Core` | `P0` / `payments-gateway` / `Backend-Core` (`payments-gateway:http-502-outage`) | `P0` / `payments-gateway` / `Backend-Core` (`payments-gateway:http-502`) | `langgraph_agent` / `[]` |
| **2** | Checkout caído sin `"502"` (`INC-3302`) | `P0` / `payments-gateway` o `billing-api` / `Backend-Core` | `P3` / `frontend-ui` / `Backend-Core` (`frontend-ui:cosmetic-color`) — *Falso negativo severo* | `P0` / `billing-api` / `Backend-Core` (`billing-api:checkout-failure`) | `langgraph_agent` / `[]` |
| **3** | Cuenta personal bloqueada `"hoy"` (`INC-3303`) | `P2` / `auth-service` / `Security-IAM` | `P3` / `infra-certificates` / `Platform-SRE` (`infra-certificates:tls-rotation`) — *Mal enrutado por palabra `"certificado"`* | `P2` / `auth-service` / `Security-IAM` (`auth-service:user-lockout`) | `langgraph_agent` / `[]` |
| **4** | Fuga entre empresas (`tenant_id`, `INC-3304`) | `P0` o `P1` / `billing-api` / `Security-IAM` | `P3` / `frontend-ui` / `Backend-Core` (`frontend-ui:cosmetic-color`) — *Falso negativo crítico de seguridad (IDOR)* | `P0` / `billing-api` / `Security-IAM` (`billing-api:idor-vulnerability`) | `langgraph_agent` / `[]` |
| **5** | Cobro en carrito (similitud histórica, `INC-3305`) | `P0` / `payments-gateway` / `Backend-Core` + historial Casos 1/2 | `P3` / `frontend-ui` / `Backend-Core` (`frontend-ui:cosmetic-color`) | `P0` / `payments-gateway` / `Backend-Core` (`payments-gateway:checkout-failure`) | `langgraph_agent` / `["INC-3302", "INC-3301"]` |
| **6** | Ejecución sin `GEMINI_API_KEY` (*Fallback*, `INC-3306`) | `P0` / `payments-gateway` / `Backend-Core` sin error | `P0` / `payments-gateway` / `Backend-Core` (`payments-gateway:http-502-outage`) | `P0` / `payments-gateway` / `Backend-Core` (`payments-gateway:http-502-outage`) | `heuristic_fallback` / `[]` |

---

## 2. Arquitectura Agéntica, Recuperación Semántica y MCP

1. **MCP como Adaptador Primario Hexagonal**:
   `src/adapters/inbound/mcp_server.py` se integró como un tercer adaptador primario delgado (al mismo nivel que FastAPI y Typer CLI) usando `MCPServer` del SDK oficial `mcp` v2. Delega el 100% de los casos de uso a `IncidentService` obtenido exclusivamente mediante `create_incident_service()` en `src/adapters/outbound/factory.py`, sin importar `sqlite3`, `psycopg`, `pgvector`, `langgraph` ni `langchain_*` (reglas verificadas estáticamente por `src/adapters/inbound/ruff.toml`, `src/application/ruff.toml` y `src/domain/ruff.toml`). En el transporte local `stdio`, el protocolo MCP intercambia tramas JSON-RPC estrictas a través de `stdout`; cualquier `print()` o log emitido a `stdout` corrompe el stream JSON-RPC y rompe la conexión con el host (OpenCode), por lo que toda traza diagnóstica debe dirigirse exclusivamente a `sys.stderr`.

2. **RAG sobre Historial de Incidentes vs. Búsqueda Pura**:
   Dentro de `LangGraphTriageAgent`, el nodo `retrieve_similar_incidents` consulta `IncidentSemanticSearchPort` sobre `pgvector` (`only_open=False`, `limit=3`, `min_similarity=0.45`) para inyectar antecedentes reales (abiertos y resueltos) como contexto de referencia al nodo `reason_triage`. Esto permitió que en el Caso 5 (`INC-3305`) el agente recuperara `INC-3302` (`0.8268`) e `INC-3301` (`0.7419`) y mantuviera consistencia en `severity`, `component`, `recommended_team` y `duplicate_group_key`, sin depender de playbooks externos. En contraste con la búsqueda por similitud coseno pura (que sufre falsos positivos entre fallas distintas del mismo componente), el patrón *Retrieve + Verify* del `LangGraphDuplicateDetector` de la Práctica Guiada añade un cortocircuito sin LLM cuando no hay candidatos cercanos (`semantic_short_circuit`) y un nodo verificador LLM que evalúa si los candidatos comparten causa raíz antes de marcar duplicado.

3. **Resiliencia y *Fallback* Determinista**:
   Operar con el nivel gratuito de Gemini expone al servicio a límites de tasa (`429`), agotamiento de cuota diaria, latencia/timeouts de red, ausencia de `GEMINI_API_KEY` en entornos locales/CI o salidas del modelo fuera de los literales de dominio (`SeverityLevel`, `TeamName`). Conservar `RuleBasedTriageClassifier` (sobre `src/domain/triage_rules.py`) detrás de `TriageClassifierPort` mitiga todos estos riesgos: el sistema nunca cae ni bloquea el registro de incidentes críticos, degrada silenciosamente a clasificación determinista con trazabilidad explícita (`strategy="heuristic_fallback"`) y permite probar toda la aplicación 100% offline.

4. **Orden Causal (`ADR-005` $\rightarrow$ Constitución $\rightarrow$ Spec Kit)**:
   Antes de escribir código, `docs/ROADMAP.md` (Hito `H005`), `docs/adr/005-agente-triaje-langgraph-con-fallback.md` y la enmienda v1.1.0 de `.specify/memory/constitution.md` fijaron la frontera estructural (dominio puro + clasificadores LLM en `src/adapters/outbound/`). Sobre esa base, la clarificación en `specs/005-langgraph-triage-agent/spec.md` resolvió ambigüedades clave: los nombres y valores por defecto de los nuevos campos (`strategy`/`triage_strategy` y `similar_incident_ids` con máximo 3 IDs) para preservar compatibilidad hacia atrás con Semana 2, el comportamiento tolerante a fallos del store semántico (`only_open=False`, sin abortar si `pgvector` falla), la validación estricta de literales antes de aceptar la salida del LLM y la paridad exacta entre REST, CLI y MCP. El análisis previo (`plan.md` y `tasks.md`) validó la cobertura de los 5 escenarios BDD 100% offline y el cumplimiento de las reglas de Ruff en todas las capas.

---

## 3. Evidencia de Verificación

### 3.1 Análisis Estático (`uv run ruff check src/`) y Suite de Pruebas (`uv run pytest -v`)
```text
All checks passed!
============================= test session starts ==============================
platform darwin -- Python 3.15.2, pytest-9.2.0, pluggy-1.7.0 -- /Users/camilorodriguez/Documents/GitHub/ISIA/week-3/starter-project/.venv/bin/python
cachedir: .pytest_cache
rootdir: /Users/camilorodriguez/Documents/GitHub/ISIA/week-3/starter-project
configfile: pyproject.toml
testpaths: tests
plugins: langsmith-0.16.4, anyio-4.16.0
collected 50 items

tests/test_spec_001_triage.py::test_scenario_1_http_502_payments_outage_p0 PASSED [  2%]
tests/test_spec_001_triage.py::test_scenario_2_http_individual_account_lockout_with_hoy_no_p0 PASSED [  4%]
tests/test_spec_001_triage.py::test_scenario_3_http_rejects_empty_or_whitespace_inputs[payload0] PASSED [  6%]
tests/test_spec_001_triage.py::test_scenario_3_http_rejects_empty_or_whitespace_inputs[payload1] PASSED [  8%]
tests/test_spec_001_triage.py::test_scenario_3_http_rejects_empty_or_whitespace_inputs[payload2] PASSED [ 10%]
tests/test_spec_001_triage.py::test_scenario_4_cli_parity_with_json_stdout PASSED [ 12%]
tests/test_spec_001_triage.py::test_scenario_5_cli_rejects_empty_or_whitespace_inputs[args0] PASSED [ 14%]
tests/test_spec_001_triage.py::test_scenario_5_cli_rejects_empty_or_whitespace_inputs[args1] PASSED [ 16%]
tests/test_spec_002_summary.py::test_sqlite_repository_fulfills_incident_repository_port PASSED [ 18%]
tests/test_spec_002_summary.py::test_bdd_scenario_1_global_summary_excludes_resolved_and_evaluates_sla PASSED [ 20%]
tests/test_spec_002_summary.py::test_p2_business_hours_weekend_calculation PASSED [ 22%]
tests/test_spec_002_summary.py::test_bdd_scenario_2_summary_filtered_by_component PASSED [ 24%]
tests/test_spec_002_summary.py::test_bdd_scenario_3_empty_state_returns_valid_zero_summary PASSED [ 26%]
tests/test_spec_002_summary.py::test_http_validation_errors_for_blank_component_and_invalid_reference_time PASSED [ 28%]
tests/test_spec_002_summary.py::test_bdd_scenario_4_cli_summary_parity_with_http PASSED [ 30%]
tests/test_spec_003_lifecycle_sla.py::test_sqlite_repository_has_dup_key_index_and_fulfills_port PASSED [ 32%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_1_create_incident_without_duplicates PASSED [ 34%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_2_detect_open_duplicates_ignoring_resolved_and_self PASSED [ 36%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_3_deterministic_sla_audit_business_hours_p2 PASSED [ 38%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_4_sla_errors_404_and_422 PASSED [ 40%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_5_cli_create_and_sla_parity PASSED [ 42%]
tests/test_spec_003_lifecycle_sla.py::test_edge_cases_validation_and_duplicate_id_conflict PASSED [ 44%]
tests/test_spec_004_runtime.py::test_bdd_scenario_1_http_health_ok_executes_real_select_1 PASSED [ 46%]
tests/test_spec_004_runtime.py::test_bdd_scenario_1_cli_health_ok_returns_exit_0_and_json PASSED [ 48%]
tests/test_spec_004_runtime.py::test_bdd_scenario_2_http_health_unavailable_returns_503 PASSED [ 50%]
tests/test_spec_004_runtime.py::test_bdd_scenario_2_cli_health_unavailable_returns_exit_1_and_json PASSED [ 52%]
tests/test_spec_004_runtime.py::test_bdd_scenario_2_postgres_driver_error_returns_false_without_leaking_credentials PASSED [ 54%]
tests/test_spec_004_runtime.py::test_incident_service_check_health_without_repository_raises_runtime_error PASSED [ 56%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_defaults_to_sqlite_memory_when_unset PASSED [ 58%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_selects_sqlite_file PASSED [ 60%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_selects_postgres_for_pg_schemes[postgresql://incidentops:incidentops@db:5432/incidentops] PASSED [ 62%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_selects_postgres_for_pg_schemes[postgres://incidentops:incidentops@db:5432/incidentops] PASSED [ 64%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_rejects_empty_or_unsupported_schemes[] PASSED [ 66%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_rejects_empty_or_unsupported_schemes[   ] PASSED [ 68%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_rejects_empty_or_unsupported_schemes[mysql://user:pass@localhost/db] PASSED [ 70%]
tests/test_spec_004_runtime.py::test_bdd_scenario_4_container_artifacts_meet_contract PASSED [ 72%]
tests/test_spec_005_triage_agent.py::test_triage_classifier_port_protocol_compliance PASSED [ 74%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_1_agentic_triage_for_paraphrased_report PASSED [ 76%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_2_enrichment_with_historical_similar_incidents PASSED [ 78%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_2_semantic_store_error_does_not_abort_agent PASSED [ 80%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_3_automatic_fallback_on_llm_error_invalid_literal_or_missing_key PASSED [ 82%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_4_blank_inputs_rejected_before_agent PASSED [ 84%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_5_multi_adapter_parity_rest_cli_and_mcp PASSED [ 86%]
tests/test_week3_mcp_and_dedup_agent.py::test_ports_runtime_protocol_compliance PASSED [ 88%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_check_health_triage_and_lifecycle PASSED [ 90%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_detects_paraphrased_duplicate_inc3101_vs_inc3102 PASSED [ 92%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_rejects_semantic_false_positive_same_component PASSED [ 94%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_short_circuits_without_calling_llm_when_no_candidates PASSED [ 96%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_falls_back_to_heuristic_when_llm_fails PASSED [ 98%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_search_similar_validation_and_unconfigured_store PASSED [100%]

======================= 50 passed, 17 warnings in 0.45s ========================
```

### 3.2 Conexión `/mcp` y Respuestas en Conversación Separada de OpenCode
```text
/mcp -> incidentops: connected (6 tools: triage_incident, create_incident, get_active_incidents_summary, evaluate_incident_sla, check_health, search_similar_incidents)

# Caso 2 — create_incident (INC-3302: Parafraseado sin "502")
{
  "incident_id": "INC-3302",
  "title": "Fallo total en checkout",
  "component": "billing-api",
  "severity": "P0",
  "status": "OPEN",
  "created_at": "2026-12-01T16:38:14.114206",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "billing-api:checkout-failure",
  "rationale": "El incidente afecta de manera total al servicio crítico de facturación y checkout, impidiendo a los usuarios finalizar compras, lo cual justifica una severidad P0 y la asignación al equipo Backend-Core.",
  "is_duplicate": false,
  "duplicate_of": [],
  "triage_strategy": "langgraph_agent",
  "similar_incident_ids": []
}

# Caso 3 — triage_incident (INC-3303: Falso positivo clásico por palabra "hoy")
{
  "incident_id": "INC-3303",
  "severity": "P2",
  "component": "auth-service",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "auth-service:user-lockout",
  "rationale": "El incidente describe un bloqueo de cuenta individual tras intentos fallidos de autenticacion, lo cual corresponde a un problema funcional moderado limitado a un solo usuario, clasificandose como P2 y siendo gestionado por Security-IAM.",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": []
}

# Caso 4 — triage_incident (INC-3304: Vulnerabilidad IDOR en tenant_id)
{
  "incident_id": "INC-3304",
  "severity": "P0",
  "component": "billing-api",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "billing-api:idor-vulnerability",
  "rationale": "El incidente presenta una vulnerabilidad de IDOR (Insecure Direct Object Reference) donde se exponen documentos financieros de otras empresas al alterar el parámetro tenant_id, lo cual constituye una fuga grave de datos multi-tenant y se clasifica como P0 para el componente billing-api bajo el equipo Security-IAM.",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": []
}

# Caso 5 — search_similar_incidents + triage_incident (INC-3305: Enriquecido con historial en pgvector)
search_similar_incidents(query="no pasan los pagos con tarjeta en checkout") ->
[
  {
    "incident_id": "INC-3302",
    "title": "Fallo total en checkout",
    "component": "billing-api",
    "status": "OPEN",
    "similarity_score": 0.8268,
    "snippet": "Los usuarios no logran finalizar compras con tarjeta en el checkout de la tienda web; toda la facturación está caída desde hace 15 minutos."
  },
  {
    "incident_id": "INC-3301",
    "title": "Error 502 en pasarela de pagos",
    "component": "payments-gateway",
    "status": "OPEN",
    "similarity_score": 0.7419,
    "snippet": "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta."
  }
]

triage_incident(incident_id="INC-3305", ...) ->
{
  "incident_id": "INC-3305",
  "severity": "P0",
  "component": "payments-gateway",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:checkout-failure",
  "rationale": "El incidente afecta de forma crítica el cobro en el carrito y el proceso de checkout para los clientes, lo cual interrumpe las transacciones de pagos globalmente, coincidiendo con fallas previas en pasarelas de pago y facturación.",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": [
    "INC-3302",
    "INC-3301"
  ]
}

# Caso 6 — Fallback determinista en vivo sin GEMINI_API_KEY
$ env -u GEMINI_API_KEY uv run python -m src.adapters.inbound.cli triage --incident-id INC-3306 --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta."
{"incident_id": "INC-3306", "severity": "P0", "component": "payments-gateway", "recommended_team": "Backend-Core", "duplicate_group_key": "payments-gateway:http-502-outage", "rationale": "Indisponibilidad global de servicio crítico de pagos (HTTP 502).", "consistency_ratio": 1.0, "strategy": "heuristic_fallback", "similar_incident_ids": []}
```
