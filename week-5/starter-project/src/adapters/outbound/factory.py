"""Fábrica de adaptadores de salida y composition root de IncidentService."""

import os
from typing import Optional

from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.adapters.outbound.observability import configure_mlflow_tracing
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import (
    DuplicateDetectorPort,
    IncidentRepositoryPort,
    IncidentSemanticSearchPort,
    TriageClassifierPort,
)
from src.application.services import IncidentService

DEFAULT_DATABASE_URL = "sqlite:///:memory:"
POSTGRES_SCHEMES: tuple[str, ...] = ("postgresql://", "postgres://")


def _parse_sqlite_path(database_url: str) -> str:
    """Extrae la ruta de archivo o ':memory:' a partir de una URL sqlite:///."""
    db_path = database_url[len("sqlite:///") :]
    return db_path if db_path else ":memory:"


def _resolve_database_url(database_url: Optional[str] = None) -> str:
    raw_url = (
        database_url
        if database_url is not None
        else os.getenv("DATABASE_URL")
    )
    if raw_url is None:
        return DEFAULT_DATABASE_URL

    resolved_url = raw_url.strip()
    if not resolved_url:
        raise ValueError(
            "DATABASE_URL no puede estar vacía. "
            "Esquemas soportados: 'sqlite:///', 'postgresql://' o 'postgres://'."
        )
    return resolved_url


def create_repository(database_url: Optional[str] = None) -> IncidentRepositoryPort:
    """Construye el adaptador de persistencia (SQLite o PostgreSQL) según DATABASE_URL."""
    resolved_url = _resolve_database_url(database_url)

    if resolved_url.startswith(POSTGRES_SCHEMES):
        return PostgresIncidentRepository(dsn=resolved_url)

    if resolved_url.startswith("sqlite:///"):
        db_path = _parse_sqlite_path(resolved_url)
        return SQLiteIncidentRepository(db_path=db_path)

    raise ValueError(
        f"Esquema de DATABASE_URL no soportado: '{resolved_url}'. "
        "Esquemas soportados: 'sqlite:///', 'postgresql://' o 'postgres://'."
    )


def create_incident_service(database_url: Optional[str] = None) -> IncidentService:
    """Construye IncidentService conectando repositorio, store vectorial y agentes LangGraph."""
    configure_mlflow_tracing()
    resolved_url = _resolve_database_url(database_url)
    repository = create_repository(database_url=resolved_url)
    heuristic_detector = HeuristicDuplicateDetector(repository=repository)
    rule_based_triage = RuleBasedTriageClassifier(strategy="heuristic_fallback")

    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
    semantic_store: Optional[IncidentSemanticSearchPort] = None
    duplicate_detector: DuplicateDetectorPort = heuristic_detector
    triage_classifier: TriageClassifierPort = rule_based_triage

    if resolved_url.startswith(POSTGRES_SCHEMES) and gemini_api_key:
        semantic_store = PgVectorIncidentSemanticStore(dsn=resolved_url)
        duplicate_detector = LangGraphDuplicateDetector(
            semantic_store=semantic_store,
            fallback_detector=heuristic_detector,
        )

    if gemini_api_key:
        triage_classifier = LangGraphTriageAgent(
            semantic_store=semantic_store,
            fallback_classifier=rule_based_triage,
        )

    return IncidentService(
        repository=repository,
        semantic_store=semantic_store,
        duplicate_detector=duplicate_detector,
        triage_classifier=triage_classifier,
    )
