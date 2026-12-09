"""Runner de evaluación en MLflow 3 para RuleBasedTriageClassifier vs. LangGraphTriageAgent."""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
from typing import Any, Callable

import mlflow

from evals.scorers.triage_scorers import (
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)
from evals.seed_corpus import prepare_eval_environment
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.application.ports import TriageClassifierPort

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "datasets" / "triage_golden.json"
DEFAULT_EXPERIMENT_NAME = "incidentops-triage-evals"
DEFAULT_TRACKING_URI = "http://localhost:5000"


def load_triage_dataset(
    dataset_path: Path | str = DEFAULT_DATASET_PATH,
) -> list[dict[str, Any]]:
    """Carga el golden dataset de triaje en el formato esperado por mlflow.genai.evaluate()."""
    raw_cases: list[dict[str, Any]] = json.loads(
        Path(dataset_path).read_text(encoding="utf-8")
    )
    return [
        {
            "inputs": case["inputs"],
            "expectations": case["expectations"],
        }
        for case in raw_cases
    ]


def build_triage_predict_fn(
    classifier: TriageClassifierPort,
) -> Callable[[str, str], dict[str, Any]]:
    """Construye predict_fn desempaquetando las 2 llaves exactas de inputs (incident_id, raw_text)."""

    def predict_fn(incident_id: str, raw_text: str) -> dict[str, Any]:
        result = classifier.classify(incident_id=incident_id, raw_text=raw_text)
        payload = asdict(result)
        payload["similar_incident_ids"] = list(result.similar_incident_ids)
        return payload

    return predict_fn


def run_triage_evaluations(
    skip_judge: bool = False,
    experiment_name: str = DEFAULT_EXPERIMENT_NAME,
    tracking_uri: str | None = None,
    dataset_path: Path | str = DEFAULT_DATASET_PATH,
) -> dict[str, dict[str, float]]:
    """Ejecuta las dos corridas comparativas de triaje en MLflow 3 sobre db-eval."""
    resolved_uri = (
        tracking_uri
        or os.getenv("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI).strip()
        or DEFAULT_TRACKING_URI
    )
    mlflow.set_tracking_uri(resolved_uri)
    mlflow.set_experiment(experiment_name)

    _, semantic_store, seeded_ids = prepare_eval_environment()
    dataset = load_triage_dataset(dataset_path=dataset_path)

    scorers: list[Any] = [
        severity_exact_match,
        team_exact_match,
        domain_contract_and_strategy,
    ]
    if not skip_judge:
        scorers.append(build_triage_rationale_judge())

    rules_baseline = RuleBasedTriageClassifier(strategy="heuristic_baseline")
    langgraph_agent = LangGraphTriageAgent(
        semantic_store=semantic_store,
        fallback_classifier=RuleBasedTriageClassifier(strategy="heuristic_fallback"),
    )

    runs_spec: list[tuple[str, TriageClassifierPort, dict[str, Any]]] = [
        (
            "triage_rules_baseline",
            rules_baseline,
            {
                "classifier": "RuleBasedTriageClassifier",
                "seed_count": len(seeded_ids),
                "skip_judge": skip_judge,
            },
        ),
        (
            "triage_langgraph_agent",
            langgraph_agent,
            {
                "classifier": "LangGraphTriageAgent",
                "gemini_model": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                "gemini_embedding_model": os.getenv(
                    "GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"
                ),
                "gemini_judge_model": os.getenv(
                    "GEMINI_JUDGE_MODEL", "gemini-2.5-flash"
                ),
                "seed_count": len(seeded_ids),
                "skip_judge": skip_judge,
            },
        ),
    ]

    summary: dict[str, dict[str, float]] = {}
    for run_name, classifier, params in runs_spec:
        with mlflow.start_run(run_name=run_name):
            mlflow.log_params(params)
            eval_result = mlflow.genai.evaluate(
                data=dataset,
                predict_fn=build_triage_predict_fn(classifier),
                scorers=scorers,
            )
            summary[run_name] = {
                k: float(v)
                for k, v in (eval_result.metrics or {}).items()
                if isinstance(v, (int, float))
            }

    return summary


def main() -> None:
    """Punto de entrada CLI: `uv run --env-file .env python -m evals.run_triage_eval`."""
    parser = argparse.ArgumentParser(
        description="Evaluación comparativa de triaje en MLflow 3."
    )
    parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Ejecuta únicamente los scorers deterministas omitiendo el LLM-as-a-Judge.",
    )
    parser.add_argument(
        "--experiment",
        default=DEFAULT_EXPERIMENT_NAME,
        help="Nombre del experimento en MLflow.",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI del servidor MLflow (por defecto MLFLOW_TRACKING_URI).",
    )
    args = parser.parse_args()

    summary = run_triage_evaluations(
        skip_judge=args.skip_judge,
        experiment_name=args.experiment,
        tracking_uri=args.tracking_uri,
    )

    print("\n=== Resumen Comparativo MLflow — Triaje ===")
    for run_name, metrics in summary.items():
        print(f"\nCorrida: {run_name}")
        for metric_name, metric_value in sorted(metrics.items()):
            print(f"  - {metric_name}: {metric_value:.4f}")


if __name__ == "__main__":
    main()
