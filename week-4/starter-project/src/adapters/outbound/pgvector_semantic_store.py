"""Adaptador secundario de búsqueda semántica sobre PostgreSQL + pgvector."""

import os
from typing import Any, Protocol

from pgvector.psycopg import register_vector
import psycopg

from src.domain.models import IncidentStatus, SimilarIncidentMatch

DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768
OPEN_STATUSES: tuple[str, ...] = ("OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED")


class EmbeddingsProvider(Protocol):
    """Contrato mínimo compatible con langchain_google_genai.GoogleGenerativeAIEmbeddings."""

    def embed_query(self, text: str) -> list[float]:
        """Genera el vector de embedding para una cadena de texto."""
        ...


class PgVectorIncidentSemanticStore:
    """Implementa IncidentSemanticSearchPort usando psycopg v3, pgvector y Gemini Embeddings."""

    def __init__(
        self,
        dsn: str,
        embeddings: EmbeddingsProvider | None = None,
        embedding_model: str | None = None,
    ) -> None:
        self._dsn = dsn
        self._embeddings = embeddings
        self._embedding_model = (
            embedding_model
            or os.getenv("GEMINI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL).strip()
            or DEFAULT_EMBEDDING_MODEL
        )
        self._schema_initialized = False

    def _get_embeddings(self) -> EmbeddingsProvider:
        if self._embeddings is None:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings

            api_key = os.getenv("GEMINI_API_KEY", "").strip()
            if not api_key:
                raise RuntimeError(
                    "GEMINI_API_KEY no está configurada para generar embeddings."
                )
            self._embeddings = GoogleGenerativeAIEmbeddings(
                model=self._embedding_model,
                google_api_key=api_key,
                output_dimensionality=EMBEDDING_DIMENSIONS,
            )
        return self._embeddings

    def _connect(self) -> psycopg.Connection[Any]:
        conn = psycopg.connect(self._dsn)
        if not self._schema_initialized:
            self._ensure_schema(conn)
            self._schema_initialized = True
        else:
            register_vector(conn)
        return conn

    def _ensure_schema(self, conn: psycopg.Connection[Any]) -> None:
        """Crea la extensión vector, registra el tipo en psycopg y crea tabla e índice HNSW."""
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        conn.commit()

        register_vector(conn)

        with conn.cursor() as cur:
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS incident_embeddings (
                    incident_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    component TEXT NOT NULL,
                    status TEXT NOT NULL,
                    embedding vector({EMBEDDING_DIMENSIONS}) NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_incident_embeddings_hnsw
                ON incident_embeddings
                USING hnsw (embedding vector_cosine_ops);
                """
            )
        conn.commit()

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Genera el embedding del incidente y lo inserta o actualiza en incident_embeddings."""
        document_text = f"{title}\n{raw_text}"
        vector = self._get_embeddings().embed_query(document_text)

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO incident_embeddings (
                        incident_id, title, raw_text, component, status, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s::vector)
                    ON CONFLICT (incident_id) DO UPDATE SET
                        title = EXCLUDED.title,
                        raw_text = EXCLUDED.raw_text,
                        component = EXCLUDED.component,
                        status = EXCLUDED.status,
                        embedding = EXCLUDED.embedding;
                    """,
                    (incident_id, title, raw_text, component, status, vector),
                )
            conn.commit()

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        """Recupera incidentes similares por similitud coseno en pgvector."""
        query_vector = self._get_embeddings().embed_query(query_text)

        where_clauses = ["(1 - (embedding <=> %s::vector)) >= %s"]
        params: list[Any] = [query_vector, query_vector, min_similarity]

        if only_open:
            where_clauses.append(
                "status IN ('OPEN', 'IN_PROGRESS', 'ESCALATION_REQUIRED')"
            )
        if exclude_incident_id is not None:
            where_clauses.append("incident_id != %s")
            params.append(exclude_incident_id)

        params.append(limit)
        where_sql = " AND ".join(where_clauses)

        sql = f"""
            SELECT
                incident_id,
                title,
                component,
                status,
                1 - (embedding <=> %s::vector) AS similarity_score,
                LEFT(raw_text, 200) AS snippet
            FROM incident_embeddings
            WHERE {where_sql}
            ORDER BY similarity_score DESC
            LIMIT %s;
        """

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()

        matches: list[SimilarIncidentMatch] = []
        for row in rows:
            matches.append(
                SimilarIncidentMatch(
                    incident_id=str(row[0]),
                    title=str(row[1]),
                    component=str(row[2]),
                    status=row[3],
                    similarity_score=round(float(row[4]), 4),
                    snippet=str(row[5]),
                )
            )
        return matches
