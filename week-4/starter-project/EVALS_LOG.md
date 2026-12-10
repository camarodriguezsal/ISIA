# Bitácora de Evaluación de Agentes (*Graders & Evals*) — Semana 4 (`EVALS_LOG.md`)

**Estudiante(s)**: `Camilo Rodriguez`
**Fecha**: `2026-12-09`
**Modelos Utilizados (`GEMINI_MODEL` / `GEMINI_JUDGE_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-3.5-flash-lite / gemini-embedding-001` *(nota: `gemini-2.5-flash` fue retirado por Google AI Studio para cuentas nuevas, por lo que se utilizó `gemini-3.5-flash-lite` como modelo activo)*
**Servidor MLflow (`MLFLOW_TRACKING_URI`)**: `http://localhost:5000`

---

## 1. Comparación Cuantitativa: *Baseline* Determinista vs. Agentes LangGraph (MLflow 3)

### 1.1 Deduplicación (`incidentops-dedup-evals` — 8 casos)

| Corrida en MLflow | `duplicate_decision_exact/mean` | `short_circuit_strategy/mean` | `dedup_rationale_groundedness/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :--- |
| `dedup_heuristic_baseline` | `0.7500` (6/8) | `0.0000` (0/8) | `0.7500` (6/8) | Acierta duplicados léxicos (`INC-1006`, `INC-3101`), trampas (`INC-3203`, `INC-4101`) y únicos (`INC-4102`, `INC-4103`), pero **falla ambos duplicados parafraseados** (`INC-1008`, `INC-3202`) por depender de igualdad exacta sobre `duplicate_group_key`. |
| `dedup_langgraph_agent` | `0.8750` (7/8) | `0.7500` (6/8) | `0.7500` (6/8) | Detecta el parafraseado `INC-3202` (`INC-1001`) y rechaza ambas trampas de falso positivo (`INC-3203`, `INC-4101`). Falla `INC-1008` (el verificador consideró vistas distintas de `INC-1003`). En `INC-4102` e `INC-4103`, `pgvector` devolvió candidatos sobre `min_similarity=0.50` e invocó al LLM en lugar de activar `semantic_short_circuit`. En `INC-3202`, el juez emitió un falso negativo (`no`) al penalizar que la justificación citara `HTTP 502` del candidato `INC-1001`. |

### 1.2 Triaje (`incidentops-triage-evals` — 10 casos)

| Corrida en MLflow | `severity_exact_match/mean` | `team_exact_match/mean` | `domain_contract_and_strategy/mean` | `triage_rationale_quality/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `triage_rules_baseline` | `0.7000` (7/10) | `0.8000` (8/10) | `0.0000` (0/10) | `0.6000` (6/10) | Falla severidad en `TRIAGE-08`, `TRIAGE-09` y `TRIAGE-10` (degradados a `P3` cosmético por ausencia de palabras clave) y falla equipo en `TRIAGE-03` (`Data-DBA` vs. `Backend-Core`) y `TRIAGE-10` (`Backend-Core` vs. `Platform-SRE`). |
| `triage_langgraph_agent` | `1.0000` (10/10) | `1.0000` (10/10) | `1.0000` (10/10) | `1.0000` (10/10) | **100% de exactitud** en severidad (`P0`–`P3`), equipo (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`), contrato/estrategia (`langgraph_agent`, cero `heuristic_fallback`) y calidad de justificación, incluyendo reportes parafraseados (`TRIAGE-08`, `TRIAGE-09`), trampa `"hoy"` (`TRIAGE-02`), IDOR (`TRIAGE-06`) y caso de borde Kubernetes Ingress (`TRIAGE-10`). |

---

## 2. Auditoría de Calibración Humano-vs-Juez (`triage_rationale_quality` sobre `triage_langgraph_agent`)

| Caso | Severidad / Equipo Obtenidos | Veredicto Humano (`yes`/`no`) | Veredicto Juez LLM (`yes`/`no`) | ¿Acuerdo? | Comentario Crítico / Motivo de Desacuerdo |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `TRIAGE-01` | `P0` / `Backend-Core` | `yes` | `yes` | Sí | Justificación precisa basada en HTTP 502 global en pasarela de pagos afectando a todos los comercios. |
| `TRIAGE-02` | `P2` / `Security-IAM` | `yes` | `yes` | Sí | Neutraliza correctamente la trampa léxica `"hoy mismo"` y justifica impacto limitado a una cuenta individual. |
| `TRIAGE-03` | `P2` / `Backend-Core` | `yes` | `yes` | Sí | Fundamenta adecuadamente la lentitud (4.5s con >10k órdenes) sin pérdida total de disponibilidad. |
| `TRIAGE-04` | `P3` / `Backend-Core` | `yes` | `yes` | Sí | Identifica con exactitud que el cambio de color del botón CSV es cosmético y sin impacto operativo. |
| `TRIAGE-05` | `P1` / `Data-DBA` | `yes` | `yes` | Sí | Cita correctamente el 94% de uso de conexiones y *timeouts* en PostgreSQL primario asignándolo a `Data-DBA`. |
| `TRIAGE-06` | `P0` / `Security-IAM` | `yes` | `yes` | Sí | Reconoce la vulnerabilidad crítica multi-tenant IDOR al alterar `company_id` sin depender de palabras clave. |
| `TRIAGE-07` | `P3` / `Platform-SRE` | `yes` | `yes` | Sí | Justifica la rotación preventiva de certificado TLS en staging (14 días) sin impacto en producción. |
| `TRIAGE-08` | `P0` / `Backend-Core` | `yes` | `yes` | Sí | Identifica caída total de checkout/facturación sin `"502"` y aprovecha consistencia con el historial `INC-1001`. |
| `TRIAGE-09` | `P0` / `Backend-Core` | `yes` | `yes` | Sí | Fundamenta la interrupción de cobro en carrito retail apoyándose en el contexto histórico recuperado en `pgvector`. |
| `TRIAGE-10` | `P1` / `Platform-SRE` | `yes` | `yes` | Sí | Clasifica correctamente el 35% de *timeouts* en Ingress de Kubernetes en producción como degradación severa `P1`. |

### Matriz de Confusión 2×2 y Análisis del Juez
- **TP** (Humano=`yes`, Juez=`yes`): `10` | **TN** (Humano=`no`, Juez=`no`): `0`
- **FP del juez** (Humano=`no`, Juez=`yes`): `0` | **FN del juez** (Humano=`yes`, Juez=`no`): `0`
- **Acuerdo simple (`(TP + TN) / 10`)**: `100%` *(Kappa de Cohen $\kappa$: indeterminado `0/0` porque $p_o = 1.0$ y $p_e = 1.0$ al ser 10/10 positivos en `triage_langgraph_agent`; esto confirma en la práctica por qué no basta un conjunto 100% positivo para certificar al juez: al auditar el mismo juez sobre `triage_rules_baseline`, detectó con precisión `4/10` veredictos `"no"` en `TRIAGE-03`, `TRIAGE-08`, `TRIAGE-09` y `TRIAGE-10`, demostrando capacidad real de rechazo ante justificaciones erróneas).*
- **Propuesta de mejora concreta a la rúbrica del juez**: `Incluir explícitamente en las instrucciones de make_judge que citar síntomas o identificadores provenientes de incidentes históricos recuperados (similar_incident_ids / candidate_ids) NO constituye una alucinación siempre que se atribuya claramente al incidente histórico (esto habría evitado el falso negativo observado en INC-3202 dentro de dedup_rationale_groundedness), y agregar ejemplos negativos sintéticos al conjunto de calibración para poder calcular Kappa de Cohen con casos TN reales.`

---

## 3. Análisis Arquitectónico y Metodológico

1. **Elección de Plataforma (`ADR-006`)**:
   **MLflow 3 autohospedado** (`ghcr.io/mlflow/mlflow:v3.18.0`) resultó la opción óptima para *IncidentOps* frente a las tres alternativas evaluadas: (a) **LangSmith** ofrece su plan gratuito solo en la nube y restringe el autohospedaje a licencias *Enterprise* pagas en Kubernetes; (b) **Arize Phoenix** usa *Elastic License 2.0* (*source-available*) y divide su SDK en múltiples paquetes Python; y (c) **Langfuse** autohospedado levanta 6–7 contenedores (incluyendo ClickHouse, Redis y MinIO) con alto consumo de RAM para desarrollo local. MLflow 3 es Apache 2.0, corre en un único contenedor liviano bajo `profiles: ["eval"]` junto a `db-eval` (`:5433/incidentops_eval`) y soporta de forma nativa `mlflow.genai.evaluate()`, `@scorer` y `make_judge` sobre `gemini:/`. Además, Ruff (`TID251`) en `src/domain/ruff.toml`, `src/application/ruff.toml` y `src/adapters/inbound/ruff.toml` bloquea cualquier `import mlflow`, protegiendo por construcción el núcleo hexagonal.

2. **Sesgos del *LLM-as-a-Judge***:
   Separar `GEMINI_JUDGE_MODEL` de `GEMINI_MODEL` mitiga el **sesgo de auto-preferencia** (*self-preference bias*), evitando que un modelo evalúe con mayor indulgencia el estilo de sus propias respuestas (en nuestra corrida real, al quedar `gemini-2.5-flash` retirado por Google AI Studio para cuentas nuevas, usamos `gemini-3.5-flash-lite` en ambos roles y documentamos explícitamente ese riesgo residual). Activar `generate_rationale_first=True` obliga al juez a articular evidencia concreta antes de emitir `"yes"` o `"no"`, reduciendo el **sesgo de verbosidad** y las aprobaciones superficiales. Finalmente, como demostró nuestra propia tabla de calibración (`10/10` `"yes"`), el acuerdo simple engaña cuando las clases están totalmente desbalanceadas: un juez trivial que siempre responda `"yes"` obtendría `100%` de acuerdo simple sin evaluar nada; por ello es imprescindible complementar con casos negativos (`triage_rules_baseline` o perturbaciones sintéticas) y Kappa de Cohen ($\kappa$).

3. **Orden Causal (`ADR-006` $\rightarrow$ Constitución $\rightarrow$ Spec Kit `006`)**:
   Formalizar primero el Hito `H006` (`docs/ROADMAP.md`), `ADR-006` y la enmienda v1.2.0 de `.specify/memory/constitution.md` fijó las fronteras innegociables antes de escribir código (`evals/` aislado, `src/` intacto, `db-eval` protegido por guarda `_eval`). Con esa base, `specs/006-triage-agent-evals/spec.md` (`/speckit.clarify`) fijó la cobertura obligatoria de los 10 casos (`P0`–`P3` y los 4 equipos), los 4 *scorers* exactos (`severity_exact_match`, `team_exact_match`, `domain_contract_and_strategy` detectando `heuristic_fallback` y `triage_rationale_quality`), y el uso exclusivo de variables reservadas (`{{ inputs }}`, `{{ outputs }}`, `{{ expectations }}`). La etapa de planificación y análisis (`plan.md` y `tasks.md`) previno la fuga de dependencias a `src/` y garantizó que `tests/test_week4_triage_evals.py` validara los 5 escenarios BDD 100% *offline*.

---

## 4. Evidencia de Verificación

### 4.1 Análisis Estático (`uv run ruff check src/ evals/ tests/`) y Suite *Offline* (`uv run pytest -v`)
```text
All checks passed!
============================= test session starts ==============================
platform darwin -- Python 3.15.2, pytest-9.2.0, pluggy-1.7.0 -- /Users/camilorodriguez/Documents/GitHub/ISIA/week-4/starter-project/.venv/bin/python
cachedir: .pytest_cache
rootdir: /Users/camilorodriguez/Documents/GitHub/ISIA/week-4/starter-project
configfile: pyproject.toml
testpaths: tests
plugins: langsmith-0.16.4, anyio-4.16.0
collected 63 items

tests/test_spec_001_triage.py::test_scenario_1_http_502_payments_outage_p0 PASSED [  1%]
tests/test_spec_001_triage.py::test_scenario_2_http_individual_account_lockout_with_hoy_no_p0 PASSED [  3%]
tests/test_spec_001_triage.py::test_scenario_3_http_rejects_empty_or_whitespace_inputs[payload0] PASSED [  4%]
tests/test_spec_001_triage.py::test_scenario_3_http_rejects_empty_or_whitespace_inputs[payload1] PASSED [  6%]
tests/test_spec_001_triage.py::test_scenario_3_http_rejects_empty_or_whitespace_inputs[payload2] PASSED [  7%]
tests/test_spec_001_triage.py::test_scenario_4_cli_parity_with_json_stdout PASSED [  9%]
tests/test_spec_001_triage.py::test_scenario_5_cli_rejects_empty_or_whitespace_inputs[args0] PASSED [ 11%]
tests/test_spec_001_triage.py::test_scenario_5_cli_rejects_empty_or_whitespace_inputs[args1] PASSED [ 12%]
tests/test_spec_002_summary.py::test_sqlite_repository_fulfills_incident_repository_port PASSED [ 14%]
tests/test_spec_002_summary.py::test_bdd_scenario_1_global_summary_excludes_resolved_and_evaluates_sla PASSED [ 15%]
tests/test_spec_002_summary.py::test_p2_business_hours_weekend_calculation PASSED [ 17%]
tests/test_spec_002_summary.py::test_bdd_scenario_2_summary_filtered_by_component PASSED [ 19%]
tests/test_spec_002_summary.py::test_bdd_scenario_3_empty_state_returns_valid_zero_summary PASSED [ 20%]
tests/test_spec_002_summary.py::test_http_validation_errors_for_blank_component_and_invalid_reference_time PASSED [ 22%]
tests/test_spec_002_summary.py::test_bdd_scenario_4_cli_summary_parity_with_http PASSED [ 23%]
tests/test_spec_003_lifecycle_sla.py::test_sqlite_repository_has_dup_key_index_and_fulfills_port PASSED [ 25%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_1_create_incident_without_duplicates PASSED [ 26%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_2_detect_open_duplicates_ignoring_resolved_and_self PASSED [ 28%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_3_deterministic_sla_audit_business_hours_p2 PASSED [ 30%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_4_sla_errors_404_and_422 PASSED [ 31%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_scenario_5_cli_create_and_sla_parity PASSED [ 33%]
tests/test_spec_003_lifecycle_sla.py::test_edge_cases_validation_and_duplicate_id_conflict PASSED [ 34%]
tests/test_spec_004_runtime.py::test_bdd_scenario_1_http_health_ok_executes_real_select_1 PASSED [ 36%]
tests/test_spec_004_runtime.py::test_bdd_scenario_1_cli_health_ok_returns_exit_0_and_json PASSED [ 38%]
tests/test_spec_004_runtime.py::test_bdd_scenario_2_http_health_unavailable_returns_503 PASSED [ 39%]
tests/test_spec_004_runtime.py::test_bdd_scenario_2_cli_health_unavailable_returns_exit_1_and_json PASSED [ 41%]
tests/test_spec_004_runtime.py::test_bdd_scenario_2_postgres_driver_error_returns_false_without_leaking_credentials PASSED [ 42%]
tests/test_spec_004_runtime.py::test_incident_service_check_health_without_repository_raises_runtime_error PASSED [ 44%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_defaults_to_sqlite_memory_when_unset PASSED [ 46%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_selects_sqlite_file PASSED [ 47%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_selects_postgres_for_pg_schemes[postgresql://incidentops:incidentops@db:5432/incidentops] PASSED [ 49%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_selects_postgres_for_pg_schemes[postgres://incidentops:incidentops@db:5432/incidentops] PASSED [ 50%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_rejects_empty_or_unsupported_schemes[] PASSED [ 52%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_rejects_empty_or_unsupported_schemes[   ] PASSED [ 53%]
tests/test_spec_004_runtime.py::test_bdd_scenario_3_factory_rejects_empty_or_unsupported_schemes[mysql://user:pass@localhost/db] PASSED [ 55%]
tests/test_spec_004_runtime.py::test_bdd_scenario_4_container_artifacts_meet_contract PASSED [ 57%]
tests/test_spec_005_triage_agent.py::test_triage_classifier_port_protocol_compliance PASSED [ 58%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_1_agentic_triage_for_paraphrased_report PASSED [ 60%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_2_enrichment_with_historical_similar_incidents PASSED [ 61%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_2_semantic_store_error_does_not_abort_agent PASSED [ 63%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_3_automatic_fallback_on_llm_error_invalid_literal_or_missing_key PASSED [ 65%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_4_blank_inputs_rejected_before_agent PASSED [ 66%]
tests/test_spec_005_triage_agent.py::test_bdd_scenario_5_multi_adapter_parity_rest_cli_and_mcp PASSED [ 68%]
tests/test_week3_mcp_and_dedup_agent.py::test_ports_runtime_protocol_compliance PASSED [ 69%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_check_health_triage_and_lifecycle PASSED [ 71%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_detects_paraphrased_duplicate_inc3101_vs_inc3102 PASSED [ 73%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_rejects_semantic_false_positive_same_component PASSED [ 74%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_short_circuits_without_calling_llm_when_no_candidates PASSED [ 76%]
tests/test_week3_mcp_and_dedup_agent.py::test_langgraph_falls_back_to_heuristic_when_llm_fails PASSED [ 77%]
tests/test_week3_mcp_and_dedup_agent.py::test_mcp_search_similar_validation_and_unconfigured_store PASSED [ 79%]
tests/test_week4_dedup_evals.py::test_load_seed_corpus_has_8_canonical_incidents_excluding_duplicates PASSED [ 80%]
tests/test_week4_dedup_evals.py::test_seed_eval_corpus_works_offline_with_in_memory_doubles PASSED [ 82%]
tests/test_week4_dedup_evals.py::test_resolve_eval_database_url_safety_guards PASSED [ 84%]
tests/test_week4_dedup_evals.py::test_dedup_golden_dataset_has_8_balanced_valid_cases PASSED [ 85%]
tests/test_week4_dedup_evals.py::test_duplicate_decision_exact_scorer_positive_and_negative PASSED [ 87%]
tests/test_week4_dedup_evals.py::test_short_circuit_strategy_scorer_cases PASSED [ 88%]
tests/test_week4_dedup_evals.py::test_build_dedup_rationale_judge_constructs_offline_with_gemini_uri PASSED [ 90%]
tests/test_week4_dedup_evals.py::test_render_experiment_markdown_formats_table_and_case_feedback PASSED [ 92%]
tests/test_week4_triage_evals.py::test_bdd_scenario_1_triage_golden_dataset_has_10_cases_with_full_coverage PASSED [ 93%]
tests/test_week4_triage_evals.py::test_bdd_scenario_2_severity_and_team_exact_match_positive_and_negative PASSED [ 95%]
tests/test_week4_triage_evals.py::test_bdd_scenario_3_domain_contract_and_strategy_detects_violations_and_fallback PASSED [ 96%]
tests/test_week4_triage_evals.py::test_bdd_scenario_4_build_triage_rationale_judge_offline_respects_env PASSED [ 98%]
tests/test_week4_triage_evals.py::test_bdd_scenario_5_run_triage_evaluations_executes_two_named_runs_offline PASSED [100%]

======================= 63 passed, 18 warnings in 2.33s ========================
```

### 4.2 Salidas de Consola de las Corridas en MLflow (`run_dedup_eval` y `run_triage_eval`)
```text
=== Resumen Comparativo MLflow — Deduplicación (incidentops-dedup-evals) ===

Corrida: dedup_heuristic_baseline
  - duplicate_decision_exact/mean: 0.7500
  - short_circuit_strategy/mean: 0.0000
  - dedup_rationale_groundedness (juez): 6/8 yes (0.7500)

Corrida: dedup_langgraph_agent
  - duplicate_decision_exact/mean: 0.8750
  - short_circuit_strategy/mean: 0.7500
  - dedup_rationale_groundedness (juez): 6/8 yes (0.7500)

=== Resumen Comparativo MLflow — Triaje (incidentops-triage-evals) ===

Corrida: triage_rules_baseline
  - domain_contract_and_strategy/mean: 0.0000
  - severity_exact_match/mean: 0.7000
  - team_exact_match/mean: 0.8000
  - triage_rationale_quality (juez): 6/10 yes (0.6000)

Corrida: triage_langgraph_agent
  - domain_contract_and_strategy/mean: 1.0000
  - severity_exact_match/mean: 1.0000
  - team_exact_match/mean: 1.0000
  - triage_rationale_quality (juez): 10/10 yes (1.0000)

Verificado en http://localhost:5000 (MLflow 3 UI) sobre db-eval (:5433/incidentops_eval) con 8 incidentes canónicos sembrados y cero alteraciones en la base operativa db (:5432/incidentops).
```

### 4.3 Re-verificación con juez de familia distinta (`GEMINI_JUDGE_MODEL=gemma-4-31b-it`)
Para evitar sesgo de auto-evaluación entre el agente generador (`gemini-3.5-flash-lite`) y el juez LLM, se actualizó `GEMINI_JUDGE_MODEL=gemma-4-31b-it` en `.env.example` y se validaron las 36 evaluaciones del juez sin errores de cuota (`0` fallos):
- **Deduplicación**: `dedup_heuristic_baseline` (`6/8 yes` = `0.7500`) vs. `dedup_langgraph_agent` (`7/8 yes` = `0.8750`, `duplicate_decision_exact=0.8750`, `short_circuit_strategy=0.7500`).
- **Triaje**: `triage_rules_baseline` (`7/10 yes` = `0.7000`) vs. `triage_langgraph_agent` (`9/10 yes` = `0.9000`, `domain_contract_and_strategy=1.0000`, `severity_exact_match=0.9000`, `team_exact_match=1.0000`).
