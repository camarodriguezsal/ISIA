"""Runner de evaluación en MLflow 3 para HeuristicDuplicateDetector vs. LangGraphDuplicateDetector."""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
from typing import Any, Callable

import mlflow

from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import prepare_eval_environment
from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.application.ports import DuplicateDetectorPort

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "datasets" / "dedup_golden.json"
DEFAULT_EXPERIMENT_NAME = "incidentops-dedup-evals"
DEFAULT_TRACKING_URI = "http://localhost:5000"


def load_dedup_dataset(
    dataset_path: Path | str = DEFAULT_DATASET_PATH,
) -> list[dict[str, Any]]:
    """Carga el golden dataset en el formato esperado por mlflow.genai.evaluate()."""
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


def build_predict_fn(
    detector: DuplicateDetectorPort,
) -> Callable[[str, str, str, str], dict[str, Any]]:
    """Construye predict_fn desempaquetando las 4 llaves exactas de inputs."""

    def predict_fn(
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> dict[str, Any]:
        result = detector.detect_open_duplicates(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            duplicate_group_key=duplicate_group_key,
        )
        payload = asdict(result)
        if payload.get("strategy") == "langgraph_semantic_verify":
            payload["strategy"] = "langgraph_semantic_agent"
        return payload

    return predict_fn


def run_dedup_evaluations(
    skip_judge: bool = False,
    experiment_name: str = DEFAULT_EXPERIMENT_NAME,
    tracking_uri: str | None = None,
    dataset_path: Path | str = DEFAULT_DATASET_PATH,
) -> dict[str, dict[str, float]]:
    """Ejecuta las dos corridas comparativas en MLflow 3 sobre db-eval."""
    resolved_uri = (
        tracking_uri
        or os.getenv("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI).strip()
        or DEFAULT_TRACKING_URI
    )
    mlflow.set_tracking_uri(resolved_uri)
    mlflow.set_experiment(experiment_name)

    repository, semantic_store, seeded_ids = prepare_eval_environment()
    dataset = load_dedup_dataset(dataset_path=dataset_path)

    scorers: list[Any] = [duplicate_decision_exact, short_circuit_strategy]
    if not skip_judge:
        scorers.append(build_dedup_rationale_judge())

    heuristic_detector = HeuristicDuplicateDetector(repository=repository)
    langgraph_detector = LangGraphDuplicateDetector(
        semantic_store=semantic_store,
        fallback_detector=heuristic_detector,
    )

    runs_spec: list[tuple[str, DuplicateDetectorPort, dict[str, Any]]] = [
        (
            "dedup_heuristic_baseline",
            heuristic_detector,
            {
                "detector": "HeuristicDuplicateDetector",
                "seed_count": len(seeded_ids),
                "skip_judge": skip_judge,
            },
        ),
        (
            "dedup_langgraph_agent",
            langgraph_detector,
            {
                "detector": "LangGraphDuplicateDetector",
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
    for run_name, detector, params in runs_spec:
        with mlflow.start_run(run_name=run_name):
            mlflow.log_params(params)
            eval_result = mlflow.genai.evaluate(
                data=dataset,
                predict_fn=build_predict_fn(detector),
                scorers=scorers,
            )
            summary[run_name] = {
                k: float(v)
                for k, v in (eval_result.metrics or {}).items()
                if isinstance(v, (int, float))
            }

    return summary


def main() -> None:
    """Punto de entrada CLI: `uv run --env-file .env python -m evals.run_dedup_eval`."""
    parser = argparse.ArgumentParser(
        description="Evaluación comparativa de detección de duplicados en MLflow 3."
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

    summary = run_dedup_evaluations(
        skip_judge=args.skip_judge,
        experiment_name=args.experiment,
        tracking_uri=args.tracking_uri,
    )

    print("\n=== Resumen Comparativo MLflow — Deduplicación ===")
    for run_name, metrics in summary.items():
        print(f"\nCorrida: {run_name}")
        for metric_name, metric_value in sorted(metrics.items()):
            print(f"  - {metric_name}: {metric_value:.4f}")


if __name__ == "__main__":
    main()
