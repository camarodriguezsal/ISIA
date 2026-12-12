"""Pruebas automatizadas 100% offline para la Práctica Guiada de Evals (Semana 4)."""

from collections import Counter
import json
from pathlib import Path

from mlflow.entities import Feedback
import pytest

from evals.inspect_eval import render_experiment_markdown
from evals.run_dedup_eval import DEFAULT_DATASET_PATH, load_dedup_dataset
from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import (
    load_seed_corpus,
    resolve_eval_database_url,
    seed_eval_corpus,
)
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.domain.models import IncidentStatus, SimilarIncidentMatch


class FakeSemanticStore:
    """Doble en memoria de IncidentSemanticSearchPort para probar seed_eval_corpus offline."""

    def __init__(self) -> None:
        self.indexed: list[dict[str, str]] = []

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        self.indexed.append(
            {
                "incident_id": incident_id,
                "title": title,
                "raw_text": raw_text,
                "component": component,
                "status": status,
            }
        )

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        return []


def test_load_seed_corpus_has_8_canonical_incidents_excluding_duplicates() -> None:
    corpus = load_seed_corpus()
    ids = [item["incident_id"] for item in corpus]

    assert len(corpus) == 8
    assert "INC-1006" not in ids
    assert "INC-1008" not in ids
    assert set(ids) == {
        "INC-1001",
        "INC-1002",
        "INC-1003",
        "INC-1004",
        "INC-1005",
        "INC-1007",
        "INC-1009",
        "INC-1010",
    }

    inc_1001 = next(item for item in corpus if item["incident_id"] == "INC-1001")
    assert inc_1001["duplicate_group_key"] == "payments-gateway:http-502-outage"
    assert inc_1001["status"] == "OPEN"


def test_seed_eval_corpus_works_offline_with_in_memory_doubles() -> None:
    repo = SQLiteIncidentRepository(db_path=":memory:")
    fake_store = FakeSemanticStore()

    seeded_ids = seed_eval_corpus(repository=repo, semantic_store=fake_store)

    assert len(seeded_ids) == 8
    assert len(fake_store.indexed) == 8
    assert repo.get_incident("INC-1001") is not None
    assert repo.get_incident("INC-1006") is None
    assert repo.get_incident("INC-1008") is None


def test_resolve_eval_database_url_safety_guards() -> None:
    valid = resolve_eval_database_url(
        eval_url="postgresql://incidentops:incidentops@localhost:5433/incidentops_eval",
        app_url="postgresql://incidentops:incidentops@localhost:5432/incidentops",
    )
    assert valid.endswith("/incidentops_eval")

    # Rechaza vacía
    with pytest.raises(ValueError):
        resolve_eval_database_url(eval_url="", app_url="")

    # Rechaza base operativa que no termina en _eval
    with pytest.raises(ValueError):
        resolve_eval_database_url(
            eval_url="postgresql://incidentops:incidentops@localhost:5432/incidentops",
            app_url="",
        )

    # Rechaza coincidencia exacta con DATABASE_URL
    with pytest.raises(ValueError):
        resolve_eval_database_url(
            eval_url="postgresql://incidentops:incidentops@localhost:5433/incidentops_eval",
            app_url="postgresql://incidentops:incidentops@localhost:5433/incidentops_eval",
        )

    # Rechaza esquema no PostgreSQL
    with pytest.raises(ValueError):
        resolve_eval_database_url(
            eval_url="sqlite:///./incidentops_eval.db",
            app_url="",
        )


def test_dedup_golden_dataset_has_8_balanced_valid_cases() -> None:
    raw_cases = json.loads(Path(DEFAULT_DATASET_PATH).read_text(encoding="utf-8"))
    assert len(raw_cases) == 8

    categories = Counter(case["category"] for case in raw_cases)
    assert categories == {
        "lexical_duplicate": 2,
        "paraphrased_duplicate": 2,
        "false_positive_trap": 2,
        "unique_incident": 2,
    }

    for case in raw_cases:
        assert set(case.keys()) == {"case_id", "category", "inputs", "expectations"}
        assert set(case["inputs"].keys()) == {
            "incident_id",
            "title",
            "raw_text",
            "duplicate_group_key",
        }
        assert set(case["expectations"].keys()) == {
            "is_duplicate",
            "duplicate_of",
            "expected_agent_strategy",
            "notes",
        }

    eval_data = load_dedup_dataset()
    assert len(eval_data) == 8
    assert all(set(item.keys()) == {"inputs", "expectations"} for item in eval_data)


def test_duplicate_decision_exact_scorer_positive_and_negative() -> None:
    ok_fb = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
        expectations={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
    )
    assert isinstance(ok_fb, Feedback)
    assert ok_fb.value == "yes"

    fail_fb = duplicate_decision_exact(
        outputs={"is_duplicate": False, "duplicate_of": []},
        expectations={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
    )
    assert isinstance(fail_fb, Feedback)
    assert fail_fb.value == "no"


def test_short_circuit_strategy_scorer_cases() -> None:
    # Cortocircuito correcto en incidente único
    sc_ok = short_circuit_strategy(
        outputs={"strategy": "semantic_short_circuit"},
        expectations={"expected_agent_strategy": "semantic_short_circuit"},
    )
    assert isinstance(sc_ok, Feedback)
    assert sc_ok.value == "yes"

    # Estrategia agéntica correcta cuando hay candidatos
    agent_ok = short_circuit_strategy(
        outputs={"strategy": "langgraph_semantic_agent"},
        expectations={"expected_agent_strategy": "langgraph_semantic_agent"},
    )
    assert agent_ok.value == "yes"

    # Fallback silencioso siempre falla
    fallback_fail = short_circuit_strategy(
        outputs={"strategy": "heuristic_fallback"},
        expectations={"expected_agent_strategy": "langgraph_semantic_agent"},
    )
    assert fallback_fail.value == "no"

    # Incidente único que invocó LLM en vez de cortocircuito falla
    missed_sc = short_circuit_strategy(
        outputs={"strategy": "langgraph_semantic_agent"},
        expectations={"expected_agent_strategy": "semantic_short_circuit"},
    )
    assert missed_sc.value == "no"


def test_build_dedup_rationale_judge_constructs_offline_with_gemini_uri() -> None:
    judge = build_dedup_rationale_judge(judge_model="gemini-2.5-flash")
    assert judge.name == "dedup_rationale_groundedness"
    assert judge.model == "gemini:/gemini-2.5-flash"


def test_render_experiment_markdown_formats_table_and_case_feedback() -> None:
    markdown = render_experiment_markdown(
        experiment_name="incidentops-dedup-evals",
        runs_metrics=[
            {
                "run_name": "dedup_heuristic_baseline",
                "metrics": {
                    "duplicate_decision_exact/mean": 0.75,
                    "short_circuit_strategy/mean": 0.0,
                },
            },
            {
                "run_name": "dedup_langgraph_agent",
                "metrics": {
                    "duplicate_decision_exact/mean": 1.0,
                    "short_circuit_strategy/mean": 1.0,
                },
            },
        ],
        run_cases={
            "dedup_heuristic_baseline": [],
            "dedup_langgraph_agent": [
                {
                    "inputs": {"incident_id": "INC-3202"},
                    "outputs": {
                        "is_duplicate": True,
                        "duplicate_of": ["INC-1001"],
                        "strategy": "langgraph_semantic_agent",
                        "rationale": "Ambos describen caída de cobros con tarjeta.",
                    },
                    "expectations": {"is_duplicate": True, "duplicate_of": ["INC-1001"]},
                    "feedbacks": [
                        {
                            "name": "duplicate_decision_exact",
                            "value": "yes",
                            "rationale": "Coincidencia exacta.",
                        }
                    ],
                }
            ],
        },
    )

    assert "# Reporte de Evaluación MLflow: `incidentops-dedup-evals`" in markdown
    assert "`dedup_heuristic_baseline`" in markdown
    assert "`dedup_langgraph_agent`" in markdown
    assert "0.7500" in markdown
    assert "1.0000" in markdown
    assert "#### `INC-3202`" in markdown
    assert "`duplicate_decision_exact` = **`yes`**" in markdown
