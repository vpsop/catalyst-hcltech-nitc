"""Settings for ingestion, read from backend/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = "postgresql://tickets:tickets@localhost:5432/tickets"

    # Must match vector(384) in sql/schema.sql
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384

    # The 3 synthetic CSVs (tickets, kb_articles, kb_chunks) in data/ at the repo root
    seed_dir: Path = BACKEND_DIR.parent / "data"

    # Retrieval (app/retrieval.py)
    retrieval_candidates: int = 50     # rows taken from each of semantic and keyword search
    rrf_k: int = 60                    # reciprocal rank fusion constant (standard value)
    duplicate_threshold: float = 0.80  # semantic similarity at which a hit is flagged as a
                                       # possible duplicate; a starting value, not tuned
    kb_chunks_per_article: int = 2     # cap so one long article can't fill the evidence list

    # Classification (app/classify.py). Neighbours are resolved/closed tickets.
    knn_neighbours: int = 10           # how many search hits to look at
    knn_min_similarity: float = 0.50   # a hit counts as a neighbour at or above this
    knn_min_neighbours: int = 3        # fewer neighbours than this -> ask the LLM
    knn_min_agreement: float = 0.60    # category vote share below this -> ask the LLM

    # Resolution draft (app/resolution.py). Starting values, not tuned.
    draft_ticket_evidence: int = 5         # resolved tickets fetched as evidence
    draft_kb_evidence: int = 5             # KB sections fetched as evidence
    evidence_min_similarity: float = 0.45  # weaker hits are not shown to the LLM
    evidence_strong_similarity: float = 0.60  # best hit below this -> escalate
    evidence_excerpt_chars: int = 1200     # per evidence item in the prompt
    step_min_support: float = 0.30         # share of a step's words found in its cited evidence

    # Overall confidence (app/pipeline.py)
    confidence_high_category: float = 0.70  # category vote share needed for HIGH

    # API (app/main.py). Any origin: the API uses no cookies or credentials, and the
    # frontend's port varies (Vite moves to 5174+ when 5173 is taken). Narrow it with
    # CORS_ORIGINS='["https://..."]' in .env when deploying.
    cors_origins: list[str] = ["*"]

    # LLM (Groq)
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    llm_timeout_s: float = 30.0

@lru_cache
def get_settings() -> Settings:
    return Settings()
