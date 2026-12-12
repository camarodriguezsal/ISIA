"""Scorers deterministas y LLM-as-a-Judge para evaluar LangGraphDuplicateDetector en MLflow 3."""

import os
from typing import Any, Literal

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"
VALID_SEMANTIC_AGENT_STRATEGIES: frozenset[str] = frozenset(
    {"langgraph_semantic_agent", "langgraph_semantic_verify"}
)


@scorer
def duplicate_decision_exact(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Verifica coincidencia exacta de is_duplicate y del conjunto duplicate_of."""
    actual_is_dup = bool(outputs.get("is_duplicate", False))
    expected_is_dup = bool(expectations.get("is_duplicate", False))
    actual_ids = set(outputs.get("duplicate_of") or [])
    expected_ids = set(expectations.get("duplicate_of") or [])

    matches = actual_is_dup == expected_is_dup and actual_ids == expected_ids
    if matches:
        rationale = (
            f"Coincidencia exacta: is_duplicate={actual_is_dup}, "
            f"duplicate_of={sorted(actual_ids)}."
        )
        return Feedback(value="yes", rationale=rationale)

    rationale = (
        f"Discrepancia en detección de duplicados: esperado is_duplicate={expected_is_dup}, "
        f"duplicate_of={sorted(expected_ids)}; obtenido is_duplicate={actual_is_dup}, "
        f"duplicate_of={sorted(actual_ids)}."
    )
    return Feedback(value="no", rationale=rationale)


@scorer
def short_circuit_strategy(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Valida outputs['strategy'] para detectar fallback silencioso y verificar cortocircuito."""
    actual_strategy = str(outputs.get("strategy", "")).strip()
    expected_strategy = str(expectations.get("expected_agent_strategy", "")).strip()

    if actual_strategy == "heuristic_fallback":
        return Feedback(
            value="no",
            rationale="Degradación silenciosa detectada: el detector cayó en 'heuristic_fallback'.",
        )

    if expected_strategy == "semantic_short_circuit":
        if actual_strategy == "semantic_short_circuit":
            return Feedback(
                value="yes",
                rationale="Cortocircuito correcto ('semantic_short_circuit') sin invocar al LLM.",
            )
        return Feedback(
            value="no",
            rationale=(
                f"Se esperaba cortocircuito 'semantic_short_circuit', "
                f"pero se ejecutó '{actual_strategy}'."
            ),
        )

    if actual_strategy in VALID_SEMANTIC_AGENT_STRATEGIES:
        return Feedback(
            value="yes",
            rationale=f"Estrategia agéntica válida ejecutada: '{actual_strategy}'.",
        )

    return Feedback(
        value="no",
        rationale=(
            f"Se esperaba estrategia agéntica '{expected_strategy}', "
            f"pero se obtuvo '{actual_strategy}'."
        ),
    )


DEDUP_JUDGE_INSTRUCTIONS = """
Eres un auditor técnico SRE evaluando la calidad y fundamentación de la justificación (`rationale`)
emitida por un sistema de detección de incidentes duplicados en IncidentOps.

Analiza cuidadosamente:
- Incidente de entrada: {{ inputs }}
- Salida producida por el sistema: {{ outputs }}
- Expectativa de referencia: {{ expectations }}

Criterios para emitir "yes":
1. `outputs["rationale"]` es coherente con la decisión (`is_duplicate` y `duplicate_of`) y con la expectativa de referencia.
2. Cita síntomas técnicos reales presentes en el incidente de entrada o en los candidatos recuperados, sin alucinar causas, componentes ni errores inexistentes.
3. Si el caso es una trampa de falso positivo, explica por qué las causas raíz son distintas; si es un duplicado real, justifica por qué comparten causa raíz o síntoma crítico; si activó cortocircuito, explica que no hubo candidatos cercanos.

Emite "no" si la justificación contradice la decisión, confunde un falso positivo con duplicado real, omite la causa real o inventa detalles técnicos no presentes en la entrada.
""".strip()


def build_dedup_rationale_judge(judge_model: str | None = None) -> Any:
    """Construye el juez LLM-as-a-Judge de MLflow 3 sobre gemini:/<model_name>."""
    resolved_model = (
        judge_model
        or os.getenv("GEMINI_JUDGE_MODEL", DEFAULT_JUDGE_MODEL).strip()
        or DEFAULT_JUDGE_MODEL
    )
    return make_judge(
        name="dedup_rationale_groundedness",
        instructions=DEDUP_JUDGE_INSTRUCTIONS,
        model=f"gemini:/{resolved_model}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )
