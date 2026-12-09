# Implementation Plan: `006-triage-agent-evals`

**Spec**: `specs/006-triage-agent-evals/spec.md`
**ADR**: `docs/adr/006-plataforma-evaluacion-agentes-mlflow.md`
**Constitution**: `.specify/memory/constitution.md` (v1.2.0)

## Arquitectura y Artefactos

Todo el código reside en `evals/` y `tests/`, manteniendo `src/` completamente intacto (verificado por `uv run ruff check src/ evals/ tests/`):

1. **Golden Dataset (`evals/datasets/triage_golden.json`)**:
   - 10 casos (`TRIAGE-01` a `TRIAGE-10`):
     - `TRIAGE-01` (`INC-1001`): `P0`, `Backend-Core`
     - `TRIAGE-02` (`INC-1002`): `P2`, `Security-IAM`
     - `TRIAGE-03` (`INC-1003`): `P2`, `Backend-Core`
     - `TRIAGE-04` (`INC-1004`): `P3`, `Backend-Core`
     - `TRIAGE-05` (`INC-1005`): `P1`, `Data-DBA`
     - `TRIAGE-06` (`INC-1007` / IDOR): `P0`, `Security-IAM`
     - `TRIAGE-07` (`INC-1010` / TLS staging): `P3`, `Platform-SRE`
     - `TRIAGE-08` (Checkout caído sin `"502"`): `P0`, `Backend-Core`
     - `TRIAGE-09` (Cobro en carrito retail con similitud histórica): `P0`, `Backend-Core`
     - `TRIAGE-10` (Ingress Kubernetes 35% timeouts): `P1`, `Platform-SRE`

2. **Scorers (`evals/scorers/triage_scorers.py`)**:
   - `severity_exact_match(outputs, expectations) -> Feedback`
   - `team_exact_match(outputs, expectations) -> Feedback`
   - `domain_contract_and_strategy(outputs, expectations) -> Feedback`
   - `build_triage_rationale_judge(judge_model=None)` con `make_judge`, `name="triage_rationale_quality"`, `model=f"gemini:/{resolved_model}"`, `feedback_value_type=Literal["yes", "no"]`, `generate_rationale_first=True`.

3. **Runner (`evals/run_triage_eval.py`)**:
   - `load_triage_dataset(dataset_path=...)`
   - `build_triage_predict_fn(classifier)` (`incident_id`, `raw_text` -> `dict` con `similar_incident_ids` serializado como `list[str]`)
   - `run_triage_evaluations(skip_judge=False, experiment_name="incidentops-triage-evals", ...)` ejecutando `"triage_rules_baseline"` y `"triage_langgraph_agent"` sobre `db-eval`.
   - CLI `main()` con `--skip-judge`, `--experiment`, `--tracking-uri`.

4. **Pruebas Offline (`tests/test_week4_triage_evals.py`)**:
   - Implementación 100% offline de los 5 escenarios BDD de `spec.md`.
