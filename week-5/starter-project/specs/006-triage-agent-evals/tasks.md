# Tasks: `006-triage-agent-evals`

## Fase 1 — Gobernanza en Orden Causal
- [x] T001 Agregar Hito `H006` en `docs/ROADMAP.md`
- [x] T002 Redactar `docs/adr/006-plataforma-evaluacion-agentes-mlflow.md` en formato MADR estricto (comparando 4 plataformas reales + diagrama Mermaid estructural)
- [x] T003 Enmendar `.specify/memory/constitution.md` con las reglas de `ADR-006` (v1.2.0)

## Fase 2 — Dataset, Scorers y Runner de Triaje (`evals/`)
- [x] T004 Crear `evals/datasets/triage_golden.json` con los 10 casos etiquetados (`TRIAGE-01` a `TRIAGE-10`)
- [x] T005 Implementar `evals/scorers/triage_scorers.py` (`severity_exact_match`, `team_exact_match`, `domain_contract_and_strategy`, `build_triage_rationale_judge`)
- [x] T006 Implementar `evals/run_triage_eval.py` comparando `triage_rules_baseline` vs. `triage_langgraph_agent` sobre `db-eval` con soporte `--skip-judge`

## Fase 3 — Pruebas BDD Offline y Verificación Estática
- [x] T007 Implementar los 5 escenarios BDD 100% offline en `tests/test_week4_triage_evals.py`
- [x] T008 Verificar `uv run ruff check src/ evals/ tests/` (*All checks passed!*) y `uv run pytest -v` (100% `PASSED`)
