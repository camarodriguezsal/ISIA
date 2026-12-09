# Feature Specification: Suite de Evaluación de `LangGraphTriageAgent` en MLflow 3

**Feature Branch**: `006-triage-agent-evals`
**Created**: 2026-12-09
**Status**: Approved
**Governance**: Hito `H006` (`docs/ROADMAP.md`), `ADR-006` (`docs/adr/006-plataforma-evaluacion-agentes-mlflow.md`), `.specify/memory/constitution.md` v1.2.0.

## Requerimiento de Negocio

> "Queremos evaluar cuantitativamente el desempeño del Agente de Triaje (`LangGraphTriageAgent`) frente al motor determinista por reglas (`RuleBasedTriageClassifier`) sobre los incidentes representativos del sistema, midiendo exactitud de severidad, exactitud de equipo, cumplimiento del contrato/estrategia y calidad de la justificación técnica con un juez LLM en nuestro servidor local de MLflow."

## Reglas Clarificadas

1. **Golden Dataset (`evals/datasets/triage_golden.json`)**:
   - Contiene exactamente **10 casos etiquetados** (`TRIAGE-01` a `TRIAGE-10`) cubriendo las 4 severidades válidas (`P0`, `P1`, `P2`, `P3`) y los 4 equipos válidos (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`).
   - Cada caso sigue la estructura `{"case_id", "category", "inputs": {"incident_id", "raw_text"}, "expectations": {"severity", "recommended_team", "expected_agent_strategy", "notes"}}`.
2. **4 Scorers en `evals/scorers/triage_scorers.py`**:
   - `severity_exact_match`: verifica `outputs["severity"] == expectations["severity"]`.
   - `team_exact_match`: verifica `outputs["recommended_team"] == expectations["recommended_team"]`.
   - `domain_contract_and_strategy`: valida que `severity` y `recommended_team` pertenezcan a los literales permitidos del dominio (`P0`–`P3` y los 4 equipos) y que `outputs["strategy"] == expectations["expected_agent_strategy"]` (`"langgraph_agent"`), detectando tanto baseline heurístico como degradaciones silenciosas a `"heuristic_fallback"`.
   - `build_triage_rationale_judge(judge_model=None)`: *LLM-as-a-Judge* creado con `make_judge(name="triage_rationale_quality", instructions=..., model=f"gemini:/{model_name}", feedback_value_type=Literal["yes", "no"], generate_rationale_first=True)` usando `GEMINI_JUDGE_MODEL` (por defecto `gemini-2.5-flash`) y únicamente variables reservadas `{{ inputs }}`, `{{ outputs }}`, `{{ expectations }}`.
3. **Runner Comparativo (`evals/run_triage_eval.py`)**:
   - Conecta a `MLFLOW_TRACKING_URI`, selecciona el experimento `"incidentops-triage-evals"`, prepara `db-eval` mediante `prepare_eval_environment()` (sin tocar `db`) y ejecuta 2 corridas nombradas:
     - `"triage_rules_baseline"` (`RuleBasedTriageClassifier(strategy="heuristic_baseline")`).
     - `"triage_langgraph_agent"` (`LangGraphTriageAgent` conectado a `PgVectorIncidentSemanticStore` sobre `db-eval`).
   - Soporta `--skip-judge` para ejecución rápida solo determinista y **no modifica ningún archivo dentro de `src/`**.

---

## Escenarios de Aceptación BDD (`Given / When / Then`)

### Escenario 1: Validación estructural del golden dataset de 10 casos
- **Given** el archivo `evals/datasets/triage_golden.json`.
- **When** se carga mediante `load_triage_dataset()` y se inspecciona su contenido.
- **Then** contiene exactamente 10 casos (`TRIAGE-01` a `TRIAGE-10`) con cobertura completa de las 4 severidades (`P0`, `P1`, `P2`, `P3`) y los 4 equipos válidos (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`), y cada caso expone `inputs` (`incident_id`, `raw_text`) y `expectations` (`severity`, `recommended_team`, `expected_agent_strategy`, `notes`).

### Escenario 2: Evaluación positiva y negativa de `severity_exact_match` y `team_exact_match`
- **Given** salidas simuladas de triaje con severidad/equipo coincidentes y discrepantes frente a las expectativas.
- **When** se ejecutan los *scorers* `severity_exact_match` y `team_exact_match`.
- **Then** ambos retornan `Feedback(value="yes", rationale=...)` ante coincidencia exacta y `Feedback(value="no", rationale=...)` ante discrepancia, explicando qué falló.

### Escenario 3: Detección de violación de literales de dominio o degradación a `heuristic_fallback`
- **Given** salidas con un literal inválido de severidad o equipo, o con `strategy="heuristic_fallback"` o `"heuristic_baseline"` cuando se esperaba `"langgraph_agent"`.
- **When** se ejecuta `domain_contract_and_strategy`.
- **Then** retorna `Feedback(value="no", rationale=...)` identificando explícitamente la violación de contrato o la degradación silenciosa, y retorna `Feedback(value="yes", ...)` únicamente cuando severidad y equipo pertenecen al catálogo cerrado y la estrategia coincide.

### Escenario 4: Construcción offline de `triage_rationale_quality` respetando `GEMINI_JUDGE_MODEL`
- **Given** un modelo de juez configurado por argumento o mediante la variable de entorno `GEMINI_JUDGE_MODEL`.
- **When** se invoca `build_triage_rationale_judge()` sin conexión a red.
- **Then** retorna el juez de MLflow 3 con `name == "triage_rationale_quality"` y `model == "gemini:/<modelo>"` sin ejecutar llamadas externas.

### Escenario 5: Ejecución comparativa de dos corridas nombradas en MLflow sobre `db-eval` sin modificar `src/`
- **Given** dobles *offline* para `prepare_eval_environment()` y `mlflow.genai.evaluate()`.
- **When** se invoca `run_triage_evaluations(skip_judge=True)`.
- **Then** prepara el entorno aislado en `db-eval`, registra exactamente dos corridas nombradas (`"triage_rules_baseline"` y `"triage_langgraph_agent"`) en el experimento `"incidentops-triage-evals"` con `predict_fn` desempaquetando `incident_id` y `raw_text`, sin modificar ningún archivo en `src/`.
