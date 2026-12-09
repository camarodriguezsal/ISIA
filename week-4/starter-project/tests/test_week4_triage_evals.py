"""Pruebas BDD 100% offline para Spec 006 — Evaluación de LangGraphTriageAgent en MLflow 3."""

from contextlib import nullcontext
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from mlflow.entities import Feedback
import pytest

from evals import run_triage_eval
from evals.scorers.triage_scorers import (
    VALID_SEVERITIES,
    VALID_TEAMS,
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository


def test_bdd_scenario_1_triage_golden_dataset_has_10_cases_with_full_coverage() -> None:
    """Escenario 1: Golden dataset de 10 casos con cobertura completa de P0-P3 y 4 equipos."""
    raw_cases: list[dict[str, Any]] = json.loads(
        Path(run_triage_eval.DEFAULT_DATASET_PATH).read_text(encoding="utf-8")
    )
    assert len(raw_cases) == 10

    case_ids = [case["case_id"] for case in raw_cases]
    assert case_ids == [f"TRIAGE-{idx:02d}" for idx in range(1, 11)]

    severities = {case["expectations"]["severity"] for case in raw_cases}
    teams = {case["expectations"]["recommended_team"] for case in raw_cases}
    assert severities == set(VALID_SEVERITIES)
    assert teams == set(VALID_TEAMS)

    for case in raw_cases:
        assert set(case.keys()) == {"case_id", "category", "inputs", "expectations"}
        assert set(case["inputs"].keys()) == {"incident_id", "raw_text"}
        assert set(case["expectations"].keys()) == {
            "severity",
            "recommended_team",
            "expected_agent_strategy",
            "notes",
        }
        assert case["expectations"]["expected_agent_strategy"] == "langgraph_agent"

    eval_data = run_triage_eval.load_triage_dataset()
    assert len(eval_data) == 10
    assert all(set(item.keys()) == {"inputs", "expectations"} for item in eval_data)


def test_bdd_scenario_2_severity_and_team_exact_match_positive_and_negative() -> None:
    """Escenario 2: Evaluación positiva y negativa de severity_exact_match y team_exact_match."""
    sev_ok = severity_exact_match(
        outputs={"severity": "P0"},
        expectations={"severity": "P0"},
    )
    assert isinstance(sev_ok, Feedback)
    assert sev_ok.value == "yes"

    sev_fail = severity_exact_match(
        outputs={"severity": "P3"},
        expectations={"severity": "P0"},
    )
    assert isinstance(sev_fail, Feedback)
    assert sev_fail.value == "no"

    team_ok = team_exact_match(
        outputs={"recommended_team": "Security-IAM"},
        expectations={"recommended_team": "Security-IAM"},
    )
    assert isinstance(team_ok, Feedback)
    assert team_ok.value == "yes"

    team_fail = team_exact_match(
        outputs={"recommended_team": "Backend-Core"},
        expectations={"recommended_team": "Security-IAM"},
    )
    assert isinstance(team_fail, Feedback)
    assert team_fail.value == "no"


def test_bdd_scenario_3_domain_contract_and_strategy_detects_violations_and_fallback() -> None:
    """Escenario 3: Detecta literales inválidos, baseline heurístico y degradación a heuristic_fallback."""
    valid_fb = domain_contract_and_strategy(
        outputs={
            "severity": "P0",
            "recommended_team": "Backend-Core",
            "strategy": "langgraph_agent",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )
    assert isinstance(valid_fb, Feedback)
    assert valid_fb.value == "yes"

    fallback_fb = domain_contract_and_strategy(
        outputs={
            "severity": "P0",
            "recommended_team": "Backend-Core",
            "strategy": "heuristic_fallback",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )
    assert fallback_fb.value == "no"
    assert "heuristic_fallback" in (fallback_fb.rationale or "")

    baseline_fb = domain_contract_and_strategy(
        outputs={
            "severity": "P0",
            "recommended_team": "Backend-Core",
            "strategy": "heuristic_baseline",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )
    assert baseline_fb.value == "no"

    invalid_literal_fb = domain_contract_and_strategy(
        outputs={
            "severity": "CRITICAL",
            "recommended_team": "Unknown-Team",
            "strategy": "langgraph_agent",
        },
        expectations={"expected_agent_strategy": "langgraph_agent"},
    )
    assert invalid_literal_fb.value == "no"


def test_bdd_scenario_4_build_triage_rationale_judge_offline_respects_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario 4: Construcción offline de triage_rationale_quality respetando GEMINI_JUDGE_MODEL."""
    monkeypatch.setenv("GEMINI_JUDGE_MODEL", "gemini-2.5-flash")
    judge_env = build_triage_rationale_judge()
    assert judge_env.name == "triage_rationale_quality"
    assert judge_env.model == "gemini:/gemini-2.5-flash"

    judge_override = build_triage_rationale_judge(judge_model="gemini-2.5-pro")
    assert judge_override.name == "triage_rationale_quality"
    assert judge_override.model == "gemini:/gemini-2.5-pro"


def test_bdd_scenario_5_run_triage_evaluations_executes_two_named_runs_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario 5: Ejecución comparativa offline de triage_rules_baseline y triage_langgraph_agent."""
    recorded_runs: list[str] = []
    recorded_experiments: list[str] = []
    recorded_params: list[dict[str, Any]] = []
    recorded_scorer_counts: list[int] = []

    monkeypatch.setattr(
        run_triage_eval,
        "prepare_eval_environment",
        lambda: (SQLiteIncidentRepository(":memory:"), None, ["INC-1001"] * 8),
    )
    monkeypatch.setattr(run_triage_eval.mlflow, "set_tracking_uri", lambda uri: None)
    monkeypatch.setattr(
        run_triage_eval.mlflow,
        "set_experiment",
        lambda name: recorded_experiments.append(name),
    )
    monkeypatch.setattr(
        run_triage_eval.mlflow,
        "start_run",
        lambda run_name: (recorded_runs.append(run_name), nullcontext())[1],
    )
    monkeypatch.setattr(
        run_triage_eval.mlflow,
        "log_params",
        lambda params: recorded_params.append(dict(params)),
    )

    def fake_evaluate(data: Any, predict_fn: Any, scorers: Any) -> Any:
        recorded_scorer_counts.append(len(scorers))
        sample_inputs = data[0]["inputs"]
        prediction = predict_fn(**sample_inputs)
        assert "severity" in prediction
        assert "recommended_team" in prediction
        assert "strategy" in prediction
        assert isinstance(prediction["similar_incident_ids"], list)
        return SimpleNamespace(
            metrics={
                "severity_exact_match/mean": 1.0,
                "team_exact_match/mean": 1.0,
                "domain_contract_and_strategy/mean": 1.0,
            }
        )

    monkeypatch.setattr(run_triage_eval.mlflow.genai, "evaluate", fake_evaluate)

    summary = run_triage_eval.run_triage_evaluations(skip_judge=True)

    assert recorded_experiments == ["incidentops-triage-evals"]
    assert recorded_runs == ["triage_rules_baseline", "triage_langgraph_agent"]
    assert recorded_scorer_counts == [3, 3]
    assert set(summary.keys()) == {"triage_rules_baseline", "triage_langgraph_agent"}
    assert len(recorded_params) == 2
