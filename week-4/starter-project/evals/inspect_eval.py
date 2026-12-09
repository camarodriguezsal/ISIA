"""Inspector CLI/Markdown de corridas y trazas de evaluación en MLflow 3."""

import argparse
import json
import os
from pathlib import Path
from typing import Any

import mlflow

DEFAULT_EXPERIMENT_NAME = "incidentops-dedup-evals"
DEFAULT_TRACKING_URI = "http://localhost:5000"


def _format_json_compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def render_experiment_markdown(
    experiment_name: str,
    runs_metrics: list[dict[str, Any]],
    run_cases: dict[str, list[dict[str, Any]]],
) -> str:
    """Función pura que renderiza tabla comparativa de métricas y detalle caso por caso."""
    lines: list[str] = [
        f"# Reporte de Evaluación MLflow: `{experiment_name}`",
        "",
        "## 1. Tabla Comparativa de Métricas (`*/mean`)",
        "",
    ]

    mean_keys = sorted(
        {
            key
            for run in runs_metrics
            for key in (run.get("metrics") or {}).keys()
            if key.endswith("/mean")
        }
    )
    if not mean_keys:
        mean_keys = sorted(
            {
                key
                for run in runs_metrics
                for key in (run.get("metrics") or {}).keys()
            }
        )

    header = ["Corrida (`run_name`)"] + [f"`{k}`" for k in mean_keys]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join([":---"] + [":---:"] * len(mean_keys)) + " |")

    for run in runs_metrics:
        run_name = str(run.get("run_name", "unnamed"))
        metrics = run.get("metrics") or {}
        row = [f"`{run_name}`"]
        for key in mean_keys:
            val = metrics.get(key)
            row.append(f"{float(val):.4f}" if isinstance(val, (int, float)) else "—")
        lines.append("| " + " | ".join(row) + " |")

    lines.extend(["", "## 2. Detalle Caso por Caso", ""])

    for run in runs_metrics:
        run_name = str(run.get("run_name", "unnamed"))
        lines.append(f"### Corrida: `{run_name}`")
        lines.append("")

        cases = sorted(
            run_cases.get(run_name, []),
            key=lambda item: str((item.get("inputs") or {}).get("incident_id", "")),
        )
        if not cases:
            lines.append("_Sin trazas registradas para esta corrida._")
            lines.append("")
            continue

        for case in cases:
            inputs = case.get("inputs") or {}
            outputs = case.get("outputs") or {}
            expectations = case.get("expectations") or {}
            feedbacks = case.get("feedbacks") or []
            incident_id = inputs.get("incident_id", "N/A")

            lines.append(f"#### `{incident_id}`")
            lines.append(f"- **Salida estructurada**: `{_format_json_compact(outputs)}`")
            if isinstance(outputs, dict) and "rationale" in outputs:
                lines.append(f"- **Rationale generado**: {outputs['rationale']}")
            if expectations:
                lines.append(f"- **Expectativas**: `{_format_json_compact(expectations)}`")
            if feedbacks:
                lines.append("- **Feedbacks (Scorers / Juez)**:")
                for fb in feedbacks:
                    fb_name = fb.get("name", "scorer")
                    fb_value = fb.get("value", "N/A")
                    fb_rationale = fb.get("rationale", "")
                    lines.append(f"  - `{fb_name}` = **`{fb_value}`** — {fb_rationale}")
            lines.append("")

    return "\n".join(lines).strip() + "\n"


def _extract_case_from_trace(trace: Any) -> dict[str, Any]:
    """Extrae inputs, outputs, expectations y feedbacks de una traza de MLflow 3."""
    root_span = None
    spans = getattr(getattr(trace, "data", None), "spans", None) or []
    if spans:
        root_span = next(
            (s for s in spans if getattr(s, "parent_id", None) is None),
            spans[0],
        )

    inputs = getattr(root_span, "inputs", None) or {}
    outputs = getattr(root_span, "outputs", None) or {}

    expectations: dict[str, Any] = {}
    feedbacks: list[dict[str, Any]] = []
    assessments = getattr(getattr(trace, "info", None), "assessments", None) or []
    for assessment in assessments:
        name = str(getattr(assessment, "name", "assessment"))
        expectation_obj = getattr(assessment, "expectation", None)
        feedback_obj = getattr(assessment, "feedback", None)
        if expectation_obj is not None:
            expectations[name] = getattr(expectation_obj, "value", None)
        elif feedback_obj is not None:
            feedbacks.append(
                {
                    "name": name,
                    "value": getattr(feedback_obj, "value", None),
                    "rationale": getattr(assessment, "rationale", "") or "",
                }
            )

    return {
        "inputs": inputs if isinstance(inputs, dict) else {"raw": inputs},
        "outputs": outputs if isinstance(outputs, dict) else {"raw": outputs},
        "expectations": expectations,
        "feedbacks": feedbacks,
    }


def inspect_experiment(
    experiment_name: str = DEFAULT_EXPERIMENT_NAME,
    run_name_filter: str | None = None,
    tracking_uri: str | None = None,
) -> str:
    """Consulta MLflow 3 para la corrida más reciente por run_name y renderiza Markdown."""
    resolved_uri = (
        tracking_uri
        or os.getenv("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI).strip()
        or DEFAULT_TRACKING_URI
    )
    mlflow.set_tracking_uri(resolved_uri)

    experiment = mlflow.get_experiment_by_name(experiment_name)
    if experiment is None:
        raise ValueError(
            f"No existe el experimento '{experiment_name}' en MLflow ({resolved_uri})."
        )

    runs_df = mlflow.search_runs(
        experiment_ids=[experiment.experiment_id],
        order_by=["start_time DESC"],
    )

    latest_by_name: dict[str, dict[str, Any]] = {}
    for _, row in runs_df.iterrows():
        r_name = str(row.get("tags.mlflow.runName") or row.get("run_id"))
        if run_name_filter and r_name != run_name_filter:
            continue
        if r_name in latest_by_name:
            continue

        metrics = {
            col[len("metrics.") :]: float(row[col])
            for col in row.index
            if col.startswith("metrics.") and row[col] == row[col]
        }
        latest_by_name[r_name] = {
            "run_id": str(row["run_id"]),
            "run_name": r_name,
            "metrics": metrics,
        }

    runs_metrics = list(latest_by_name.values())
    run_cases: dict[str, list[dict[str, Any]]] = {}

    for run_info in runs_metrics:
        traces = mlflow.search_traces(
            locations=[experiment.experiment_id],
            run_id=run_info["run_id"],
            return_type="list",
        )
        extracted_cases = [_extract_case_from_trace(trace) for trace in traces]
        filtered_cases = [
            case
            for case in extracted_cases
            if isinstance(case.get("inputs"), dict)
            and "incident_id" in case["inputs"]
        ]
        run_cases[run_info["run_name"]] = filtered_cases or extracted_cases

    return render_experiment_markdown(
        experiment_name=experiment_name,
        runs_metrics=runs_metrics,
        run_cases=run_cases,
    )


def main() -> None:
    """Punto de entrada CLI: `uv run --env-file .env python -m evals.inspect_eval`."""
    parser = argparse.ArgumentParser(
        description="Inspecciona experimentos y trazas de MLflow 3 en consola o Markdown."
    )
    parser.add_argument(
        "--experiment",
        default=DEFAULT_EXPERIMENT_NAME,
        help="Nombre del experimento en MLflow.",
    )
    parser.add_argument(
        "--run-name",
        default=None,
        help="Filtra opcionalmente por un run_name específico.",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI del servidor MLflow (por defecto MLFLOW_TRACKING_URI).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Ruta opcional para exportar el reporte en formato Markdown.",
    )
    args = parser.parse_args()

    markdown = inspect_experiment(
        experiment_name=args.experiment,
        run_name_filter=args.run_name,
        tracking_uri=args.tracking_uri,
    )

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(markdown, encoding="utf-8")
        print(f"Reporte exportado a: {output_path}")
    else:
        print(markdown)


if __name__ == "__main__":
    main()
