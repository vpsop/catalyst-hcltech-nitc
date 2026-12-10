"""I1 Embedding service: local sentence-transformers model, loaded once.

Free, no rate limits, and nothing leaves the machine. Vectors are normalised,
so cosine similarity = dot product (matches vector_cosine_ops in pgvector).
"""

from functools import lru_cache

from langchain_huggingface import HuggingFaceEmbeddings

from app.config import get_settings


@lru_cache
def get_embedder() -> HuggingFaceEmbeddings:
    return HuggingFaceEmbeddings(
        model_name=get_settings().embedding_model,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )


def embed_query(text: str) -> list[float]:
    return get_embedder().embed_query(text)


def embed_texts(texts: list[str]) -> list[list[float]]:
    return get_embedder().embed_documents(texts)
