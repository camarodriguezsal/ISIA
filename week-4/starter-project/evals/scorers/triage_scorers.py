"""Scorers deterministas y LLM-as-a-Judge para evaluar LangGraphTriageAgent en MLflow 3."""

import os
from typing import Any, Literal

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"
VALID_SEVERITIES: frozenset[str] = frozenset({"P0", "P1", "P2", "P3"})
VALID_TEAMS: frozenset[str] = frozenset(
    {"Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"}
)


@scorer
def severity_exact_match(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Verifica coincidencia exacta de outputs['severity'] frente a expectations['severity']."""
    actual = str(outputs.get("severity", "")).strip()
    expected = str(expectations.get("severity", "")).strip()
    if actual == expected:
        return Feedback(
            value="yes",
            rationale=f"Severidad exacta: '{actual}'.",
        )
    return Feedback(
        value="no",
        rationale=f"Discrepancia de severidad: esperado '{expected}', obtenido '{actual}'.",
    )


@scorer
def team_exact_match(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Verifica coincidencia exacta de outputs['recommended_team'] frente a expectations['recommended_team']."""
    actual = str(outputs.get("recommended_team", "")).strip()
    expected = str(expectations.get("recommended_team", "")).strip()
    if actual == expected:
        return Feedback(
            value="yes",
            rationale=f"Equipo recomendado exacto: '{actual}'.",
        )
    return Feedback(
        value="no",
        rationale=f"Discrepancia de equipo: esperado '{expected}', obtenido '{actual}'.",
    )


@scorer
def domain_contract_and_strategy(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Valida literales cerrados del dominio y que strategy coincida sin degradar a fallback."""
    severity = str(outputs.get("severity", "")).strip()
    team = str(outputs.get("recommended_team", "")).strip()
    actual_strategy = str(outputs.get("strategy", "")).strip()
    expected_strategy = str(
        expectations.get("expected_agent_strategy", "langgraph_agent")
    ).strip()

    errors: list[str] = []
    if severity not in VALID_SEVERITIES:
        errors.append(
            f"Severidad fuera del catálogo de dominio: '{severity}' (válidas: {sorted(VALID_SEVERITIES)})."
        )
    if team not in VALID_TEAMS:
        errors.append(
            f"Equipo fuera del catálogo de dominio: '{team}' (válidos: {sorted(VALID_TEAMS)})."
        )
    if actual_strategy == "heuristic_fallback":
        errors.append(
            "Degradación silenciosa detectada: strategy='heuristic_fallback'."
        )
    elif actual_strategy != expected_strategy:
        errors.append(
            f"Estrategia inesperada: esperado '{expected_strategy}', obtenido '{actual_strategy}'."
        )

    if errors:
        return Feedback(value="no", rationale=" ".join(errors))

    return Feedback(
        value="yes",
        rationale=(
            f"Contrato de dominio y estrategia cumplidos: severity='{severity}', "
            f"recommended_team='{team}', strategy='{actual_strategy}'."
        ),
    )


TRIAGE_JUDGE_INSTRUCTIONS = """
Eres un auditor técnico SRE senior evaluando la calidad de la justificación (`rationale`)
emitida por un clasificador de triaje de incidentes en IncidentOps.

Analiza cuidadosamente:
- Reporte de entrada: {{ inputs }}
- Salida producida por el sistema: {{ outputs }}
- Expectativa de referencia: {{ expectations }}

Criterios estrictos para emitir "yes":
1. `outputs["rationale"]` está fundamentado exclusivamente en los síntomas y hechos presentes en `inputs` (y, si aplica, en `outputs["similar_incident_ids"]`), sin alucinar causas, métricas ni componentes inventados.
2. Justifica de forma técnica y coherente tanto el nivel de severidad (`outputs["severity"]`) como el equipo elegido (`outputs["recommended_team"]`).
3. Es coherente con la severidad y el equipo esperados en `expectations` (por ejemplo, no justifica una caída total de checkout como ajuste cosmético P3 ni un bloqueo individual como P0).

Emite "no" si la justificación es genérica/vaga, contradice la clasificación esperada, inventa hechos ausentes en `inputs`, o no explica adecuadamente por qué corresponde esa severidad y ese equipo.
""".strip()


def build_triage_rationale_judge(judge_model: str | None = None) -> Any:
    """Construye el juez LLM-as-a-Judge de triaje en MLflow 3 sobre gemini:/<model_name>."""
    resolved_model = (
        judge_model
        or os.getenv("GEMINI_JUDGE_MODEL", DEFAULT_JUDGE_MODEL).strip()
        or DEFAULT_JUDGE_MODEL
    )
    return make_judge(
        name="triage_rationale_quality",
        instructions=TRIAGE_JUDGE_INSTRUCTIONS,
        model=f"gemini:/{resolved_model}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
