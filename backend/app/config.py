"""Settings for ingestion, read from backend/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = "postgresql://tickets:tickets@localhost:5432/tickets"

    # Must match vector(384) in sql/schema.sql
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384

    # Seed data produced by seed/generate_tickets.py and seed/build_kb.py
    seed_dir: Path = BACKEND_DIR / "seed"

    # Retrieval (app/retrieval.py)
    retrieval_candidates: int = 50     # rows taken from each of semantic and keyword search
    rrf_k: int = 60                    # reciprocal rank fusion constant (standard value)
    duplicate_threshold: float = 0.80  # semantic similarity at which a hit is flagged as a
                                       # possible duplicate; a starting value, not tuned
    kb_chunks_per_article: int = 2     # cap so one long article can't fill the evidence list


@lru_cache
def get_settings() -> Settings:
    return Settings()
