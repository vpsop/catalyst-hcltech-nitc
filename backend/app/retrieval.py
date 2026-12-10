"""Hybrid retrieval over tickets and KB chunks.

Each search runs two independent rankings and fuses them with reciprocal rank fusion (RRF):
  semantic  pgvector cosine distance between the query embedding and stored embeddings
  keyword   Postgres full-text search: every meaningful query word is OR-ed together and
            matches are ranked with ts_rank (title words weigh more than body words)
RRF rewards rows that rank well in either list and most for rows that rank well in both,
without having to calibrate cosine scores against ts_rank scores.

Two uses:
  find_duplicates  all tickets, any status (an open outage is the most useful duplicate)
  find_evidence    resolved tickets that passed the quality gate + approved KB chunks

Every query takes the caller's allowed sensitivity levels and filters on them in SQL,
so restricted rows are never returned to a caller who may not see them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import psycopg

from app.adapters.embeddings import embed_query
from app.config import get_settings
from app.db import connect
from app.text import ticket_text

SENSITIVITY_LEVELS = ("public", "internal", "restricted")


# ---------------------------------------------------------------------- types
@dataclass
class TicketQuery:
    title: str
    description: str = ""
    symptoms: str | None = None

    @property
    def text(self) -> str:
        return ticket_text(self.title, self.description, self.symptoms)


@dataclass
class TicketFilters:
    category: str | None = None
    subcategory: str | None = None
    status: list[str] | None = None
    service: str | None = None              # matches any of the ticket's affected services
    environment: str | None = None
    assignment_group: str | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


@dataclass
class TicketHit:
    ticket_id: str
    title: str
    status: str
    category: str | None
    subcategory: str | None
    intent: str | None
    priority: str | None
    service: str | None
    assignment_group: str | None
    created_at: datetime | None
    resolved_at: datetime | None
    resolution_notes: str | None
    score: float                            # fused RRF score (higher is better)
    semantic_similarity: float | None       # cosine similarity, None if not in semantic list
    keyword_rank: int | None                # position in the keyword list, 1-based
    matched_terms: list[str] = field(default_factory=list)
    possible_duplicate: bool = False

    @property
    def match_reasons(self) -> list[str]:
        reasons = []
        if self.semantic_similarity is not None:
            reasons.append(f"semantic {self.semantic_similarity:.2f}")
        if self.matched_terms:
            reasons.append("keyword: " + ", ".join(self.matched_terms[:6]))
        return reasons


@dataclass
class KBHit:
    chunk_id: str
    article_id: str
    article_title: str
    section: str | None
    text: str
    version: int
    score: float
    semantic_similarity: float | None
    keyword_rank: int | None
    matched_terms: list[str] = field(default_factory=list)

    @property
    def match_reasons(self) -> list[str]:
        reasons = []
        if self.semantic_similarity is not None:
            reasons.append(f"semantic {self.semantic_similarity:.2f}")
        if self.matched_terms:
            reasons.append("keyword: " + ", ".join(self.matched_terms[:6]))
        return reasons


@dataclass
class Evidence:
    tickets: list[TicketHit]
    kb: list[KBHit]


# ------------------------------------------------------------------ internals
# Keyword query: OR of the query's own lexemes (stemmed, stop words removed by the
# 'english' config). The stored tsv columns use the same config, so lexemes match.
# Lexemes are quoted so tokens like 'gp-eu.corp-remote.net' can't break tsquery syntax.
_KEYWORD_QUERY_CTE = """
    query_lexemes AS (
        SELECT COALESCE(array_agg(DISTINCT lexeme), '{}') AS lex
        FROM unnest(to_tsvector('english', %(text)s))
    ),
    q AS (
        SELECT lex,
               to_tsquery('simple', array_to_string(
                   ARRAY(SELECT quote_literal(x) FROM unnest(lex) AS x), ' | ')) AS query
        FROM query_lexemes
    )
"""


def _check_sensitivity(allowed: tuple[str, ...] | list[str]) -> list[str]:
    allowed = list(allowed)
    if not allowed:
        raise ValueError("allowed_sensitivity must name at least one level")
    unknown = set(allowed) - set(SENSITIVITY_LEVELS)
    if unknown:
        raise ValueError(f"unknown sensitivity levels: {sorted(unknown)}")
    return allowed


def _ticket_where(filters: TicketFilters | None, reference_only: bool,
                  exclude_id: str | None, params: dict) -> str:
    """WHERE clause for tickets (alias t). Column names are fixed; values are parameters."""
    clauses = ["t.sensitivity = ANY(%(sensitivity)s)"]
    if reference_only:
        clauses.append("t.is_reference")
    if exclude_id:
        clauses.append("t.id <> %(exclude_id)s")
        params["exclude_id"] = exclude_id
    f = filters or TicketFilters()
    for col in ("category", "subcategory", "environment", "assignment_group"):
        value = getattr(f, col)
        if value:
            clauses.append(f"t.{col} = %({col})s")
            params[col] = value
    if f.status:
        clauses.append("t.status = ANY(%(status)s)")
        params["status"] = list(f.status)
    if f.service:
        clauses.append("%(service)s = ANY(t.affected_services)")
        params["service"] = f.service
    if f.created_from:
        clauses.append("t.created_at >= %(created_from)s")
        params["created_from"] = f.created_from
    if f.created_to:
        clauses.append("t.created_at < %(created_to)s")
        params["created_to"] = f.created_to
    return " AND ".join(clauses)


def _use_iterative_scan(conn: psycopg.Connection) -> None:
    # With filters in the WHERE clause, a plain HNSW scan can return fewer rows than LIMIT.
    # Iterative scans (pgvector >= 0.8) keep scanning until enough rows pass the filters.
    # relaxed_order is fine because results are re-ranked by fusion afterwards.
    conn.execute("SET LOCAL hnsw.iterative_scan = 'relaxed_order'")


def _rrf(semantic: list[str], keyword: list[str], k: int) -> dict[str, float]:
    scores: dict[str, float] = {}
    for ranked in (semantic, keyword):
        for rank, key in enumerate(ranked, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    return scores


def _vector(embedding) -> np.ndarray:
    v = np.asarray(embedding, dtype=np.float32)
    dim = get_settings().embedding_dim
    if v.shape != (dim,):
        raise ValueError(f"query embedding has shape {v.shape}, expected ({dim},)")
    return v


# ------------------------------------------------------------- ticket search
def search_tickets(
    text: str,
    embedding,
    allowed_sensitivity: tuple[str, ...] | list[str],
    *,
    reference_only: bool = False,
    filters: TicketFilters | None = None,
    exclude_id: str | None = None,
    limit: int = 10,
) -> list[TicketHit]:
    """Hybrid search over tickets. Prefer find_duplicates / find_evidence."""
    settings = get_settings()
    n = settings.retrieval_candidates
    params: dict = {"text": text, "q": _vector(embedding), "n": n,
                    "sensitivity": _check_sensitivity(allowed_sensitivity)}
    where = _ticket_where(filters, reference_only, exclude_id, params)

    with connect() as conn, conn.transaction():
        _use_iterative_scan(conn)
        semantic = conn.execute(
            f"""SELECT t.id, 1 - (t.embedding <=> %(q)s) AS similarity
                FROM tickets t
                WHERE t.embedding IS NOT NULL AND {where}
                ORDER BY t.embedding <=> %(q)s
                LIMIT %(n)s""",
            params,
        ).fetchall()
        keyword = conn.execute(
            f"""WITH {_KEYWORD_QUERY_CTE}
                SELECT t.id,
                       ARRAY(SELECT u.lexeme FROM unnest(t.tsv) AS u WHERE u.lexeme = ANY(q.lex)) AS terms
                FROM tickets t, q
                WHERE t.tsv @@ q.query AND {where}
                ORDER BY ts_rank(t.tsv, q.query) DESC, t.id
                LIMIT %(n)s""",
            params,
        ).fetchall()

        semantic.sort(key=lambda r: r["similarity"], reverse=True)  # relaxed_order may be inexact
        sem_ids = [r["id"] for r in semantic]
        kw_ids = [r["id"] for r in keyword]
        fused = _rrf(sem_ids, kw_ids, settings.rrf_k)
        top = sorted(fused, key=lambda i: (-fused[i], i))[:limit]
        if not top:
            return []

        rows = {r["id"]: r for r in conn.execute(
            """SELECT id, title, status, category, subcategory, intent, priority, service,
                      assignment_group, created_at, resolved_at, resolution_notes
               FROM tickets WHERE id = ANY(%s)""",
            (top,),
        ).fetchall()}

    similarity = {r["id"]: float(r["similarity"]) for r in semantic}
    kw_rank = {i: pos for pos, i in enumerate(kw_ids, start=1)}
    terms = {r["id"]: sorted(r["terms"]) for r in keyword}
    hits = []
    for tid in top:
        r = rows[tid]
        sim = similarity.get(tid)
        hits.append(TicketHit(
            ticket_id=tid, title=r["title"], status=r["status"], category=r["category"],
            subcategory=r["subcategory"], intent=r["intent"], priority=r["priority"], service=r["service"],
            assignment_group=r["assignment_group"], created_at=r["created_at"],
            resolved_at=r["resolved_at"], resolution_notes=r["resolution_notes"],
            score=fused[tid], semantic_similarity=sim, keyword_rank=kw_rank.get(tid),
            matched_terms=terms.get(tid, []),
            possible_duplicate=sim is not None and sim >= settings.duplicate_threshold,
        ))
    return hits


def list_tickets(
    allowed_sensitivity: tuple[str, ...] | list[str],
    *,
    filters: TicketFilters | None = None,
    limit: int = 50,
) -> list[dict]:
    """Filtered ticket list without a search query, newest first."""
    params: dict = {"sensitivity": _check_sensitivity(allowed_sensitivity), "limit": limit}
    where = _ticket_where(filters, False, None, params)
    with connect() as conn:
        return conn.execute(
            f"""SELECT t.id AS ticket_id, t.title, t.status, t.category, t.subcategory, t.intent,
                       t.priority, t.service, t.environment, t.assignment_group, t.created_at,
                       t.resolved_at
                FROM tickets t WHERE {where}
                ORDER BY t.created_at DESC, t.id DESC LIMIT %(limit)s""",
            params,
        ).fetchall()


# ----------------------------------------------------------------- KB search
def search_kb(
    text: str,
    embedding,
    allowed_sensitivity: tuple[str, ...] | list[str],
    *,
    category: str | None = None,
    limit: int = 5,
) -> list[KBHit]:
    """Hybrid search over chunks of approved KB articles the caller may see."""
    settings = get_settings()
    n = settings.retrieval_candidates
    params: dict = {"text": text, "q": _vector(embedding), "n": n,
                    "sensitivity": _check_sensitivity(allowed_sensitivity)}
    where = "a.approved AND a.sensitivity = ANY(%(sensitivity)s)"
    if category:
        where += " AND a.category = %(category)s"
        params["category"] = category

    with connect() as conn, conn.transaction():
        _use_iterative_scan(conn)
        semantic = conn.execute(
            f"""SELECT k.id, 1 - (k.embedding <=> %(q)s) AS similarity
                FROM kb_chunks k JOIN kb_articles a ON a.id = k.article_id
                WHERE k.embedding IS NOT NULL AND {where}
                ORDER BY k.embedding <=> %(q)s
                LIMIT %(n)s""",
            params,
        ).fetchall()
        keyword = conn.execute(
            f"""WITH {_KEYWORD_QUERY_CTE}
                SELECT k.id,
                       ARRAY(SELECT u.lexeme FROM unnest(k.tsv) AS u WHERE u.lexeme = ANY(q.lex)) AS terms
                FROM kb_chunks k JOIN kb_articles a ON a.id = k.article_id, q
                WHERE k.tsv @@ q.query AND {where}
                ORDER BY ts_rank(k.tsv, q.query) DESC, k.id
                LIMIT %(n)s""",
            params,
        ).fetchall()

        semantic.sort(key=lambda r: r["similarity"], reverse=True)
        sem_ids = [r["id"] for r in semantic]
        kw_ids = [r["id"] for r in keyword]
        fused = _rrf(sem_ids, kw_ids, settings.rrf_k)
        ranked = sorted(fused, key=lambda i: (-fused[i], i))
        if not ranked:
            return []

        rows = {r["id"]: r for r in conn.execute(
            """SELECT k.id, k.article_id, k.section, k.text, a.title, a.version
               FROM kb_chunks k JOIN kb_articles a ON a.id = k.article_id
               WHERE k.id = ANY(%s)""",
            (ranked,),
        ).fetchall()}

    similarity = {r["id"]: float(r["similarity"]) for r in semantic}
    kw_rank = {i: pos for pos, i in enumerate(kw_ids, start=1)}
    terms = {r["id"]: sorted(r["terms"]) for r in keyword}
    per_article: dict[str, int] = {}
    hits = []
    for cid in ranked:
        r = rows[cid]
        if per_article.get(r["article_id"], 0) >= settings.kb_chunks_per_article:
            continue
        per_article[r["article_id"]] = per_article.get(r["article_id"], 0) + 1
        hits.append(KBHit(
            chunk_id=cid, article_id=r["article_id"], article_title=r["title"],
            section=r["section"], text=r["text"], version=r["version"], score=fused[cid],
            semantic_similarity=similarity.get(cid), keyword_rank=kw_rank.get(cid),
            matched_terms=terms.get(cid, []),
        ))
        if len(hits) == limit:
            break
    return hits


# --------------------------------------------------------------- entry points
def find_duplicates(
    query: TicketQuery,
    allowed_sensitivity: tuple[str, ...] | list[str],
    *,
    filters: TicketFilters | None = None,
    exclude_id: str | None = None,
    limit: int = 10,
) -> list[TicketHit]:
    """Tickets that may describe the same problem, in any status. Pass exclude_id when the
    query is itself a stored ticket, so it doesn't match itself."""
    return search_tickets(query.text, embed_query(query.text), allowed_sensitivity,
                          reference_only=False, filters=filters, exclude_id=exclude_id, limit=limit)


def find_evidence(
    query: TicketQuery,
    allowed_sensitivity: tuple[str, ...] | list[str],
    *,
    filters: TicketFilters | None = None,
    exclude_id: str | None = None,
    ticket_limit: int = 5,
    kb_limit: int = 5,
) -> Evidence:
    """Material a resolution can be based on: quality-gated resolved tickets and approved
    KB chunks. The query is embedded once and used for both searches."""
    embedding = embed_query(query.text)
    tickets = search_tickets(query.text, embedding, allowed_sensitivity, reference_only=True,
                             filters=filters, exclude_id=exclude_id, limit=ticket_limit)
    kb = search_kb(query.text, embedding, allowed_sensitivity,
                   category=filters.category if filters else None, limit=kb_limit)
    return Evidence(tickets=tickets, kb=kb)
