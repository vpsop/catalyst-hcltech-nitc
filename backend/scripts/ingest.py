"""Ingestion: load the seed data into Postgres (schema in sql/schema.sql).

Inputs: three CSV files in backend/seed/, produced by seed/generate_tickets.py and
seed/build_kb.py. Every ticket is loaded as a standalone row; which tickets duplicate each
other is evaluation ground truth and stays in seed/clusters.json (not loaded).
  tickets.csv                         -> tickets
  kb_articles.csv, kb_chunks.csv      -> kb_articles, kb_chunks

Derived on load:
  tickets.affected_services   the ';'-separated CSV value as TEXT[]; service = first entry
  tickets.sensitivity         SENSITIVE_SUBCATEGORIES below -> 'restricted', else 'internal'
  tickets.is_reference        quality gate (passes_quality_gate below)
  embeddings                  tickets: title + description + symptoms
                              KB chunks: article title + section + chunk text

The whole load runs in one transaction and is idempotent: rows are upserted by id, and
chunks that no longer exist are deleted. A --no-embed reload keeps stored vectors for
text that has not changed. Use --reset to empty the data tables first (this also
deletes analyses, feedback and ticket events, which reference tickets).

Run from backend/ (database from compose.yml, created with the current schema.sql):
  uv run python -m scripts.ingest              # load everything with embeddings
  uv run python -m scripts.ingest --no-embed   # fast load, embedding columns left NULL
  uv run python -m scripts.ingest --reset      # truncate data tables, then load
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import psycopg

from app.config import get_settings
from app.db import connect

# Tickets in these (category, subcategory) pairs may only be seen by roles allowed
# 'restricted' content: account compromise, malware, lost devices, vulnerability details
# and privileged accounts. Everything else is 'internal' (tickets name real users).
SENSITIVE_SUBCATEGORIES = {
    ("Security", "Suspicious Sign-in"),
    ("Security", "Malware"),
    ("Security", "Lost or Stolen Device"),
    ("Security", "Vulnerability"),
    ("Access & Identity", "Privileged Access"),
}

# Quality gate: a ticket is usable as evidence only if it was genuinely resolved and
# its notes say what was done. Closed tickets (duplicates, no-reply, low-value notes)
# never pass. Short notes are often terse but useful ("Removed hosts entry. Works."),
# so the bar is low on length.
MIN_NOTE_CHARS = 25
MIN_NOTE_WORDS = 4


def passes_quality_gate(row: dict) -> bool:
    notes = (row["resolution_notes"] or "").strip()
    return (
        row["status"] == "resolved"
        and len(notes) >= MIN_NOTE_CHARS
        and len(notes.split()) >= MIN_NOTE_WORDS
        and not notes.lower().startswith("duplicate")
    )


def ticket_sensitivity(row: dict) -> str:
    return "restricted" if (row["category"], row["subcategory"]) in SENSITIVE_SUBCATEGORIES else "internal"


# ---------------------------------------------------------------- read inputs
def read_inputs(seed_dir: Path) -> tuple[list[dict], list[dict], list[dict]]:
    paths = {name: seed_dir / name for name in
             ("tickets.csv", "kb_articles.csv", "kb_chunks.csv")}
    missing = [str(p) for p in paths.values() if not p.exists()]
    if missing:
        sys.exit("missing seed files (run seed/generate_tickets.py and seed/build_kb.py):\n  "
                 + "\n  ".join(missing))

    with paths["tickets.csv"].open(newline="", encoding="utf-8") as f:
        tickets = list(csv.DictReader(f))
    with paths["kb_articles.csv"].open(newline="", encoding="utf-8") as f:
        articles = [{
            **a,
            "version": int(a["version"]),
            "approved": a["approved"].lower() == "true",
            "is_synthetic": a["is_synthetic"].lower() == "true",
            "owner": a["owner"] or None,
            "related_clusters": [c.strip() for c in a["related_clusters"].split(";") if c.strip()],
        } for a in csv.DictReader(f)]
    with paths["kb_chunks.csv"].open(newline="", encoding="utf-8") as f:
        chunks = list(csv.DictReader(f))
    return tickets, articles, chunks


def prepare_tickets(tickets: list[dict]) -> list[dict]:
    out = []
    for r in tickets:
        services = [s.strip() for s in r["affected_services"].split(";") if s.strip()]
        out.append({
            "id": r["ticket_id"],
            "title": r["title"],
            "description": r["description"],
            "symptoms": r["symptoms"] or None,
            "affected_services": services,
            "service": services[0] if services else None,
            "assignment_group": r["assignment_group"] or None,
            "category": r["category"],
            "subcategory": r["subcategory"] or None,
            "intent": r["intent"],
            "priority": r["priority"],
            "status": r["status"],
            "sensitivity": ticket_sensitivity(r),
            "resolution_notes": r["resolution_notes"] or None,
            "created_at": r["created_at"],
            "resolved_at": r["resolved_at"] or None,
            "is_synthetic": r["is_synthetic"].lower() == "true",
            "is_reference": passes_quality_gate(r),
        })
    return out


# ----------------------------------------------------------------- embeddings
def embed(texts: list[str], label: str) -> list[np.ndarray]:
    from app.adapters.embeddings import embed_texts  # loads the model only when needed

    start = time.perf_counter()
    vectors = embed_texts(texts)
    dim = get_settings().embedding_dim
    if vectors and len(vectors[0]) != dim:
        sys.exit(f"embedding model returned {len(vectors[0])} dims, schema expects {dim}")
    print(f"  embedded {len(texts)} {label} in {time.perf_counter() - start:.1f}s")
    return [np.asarray(v, dtype=np.float32) for v in vectors]


# --------------------------------------------------------------------- writes
TICKET_COLS = ["id", "title", "description", "symptoms", "affected_services", "service",
               "assignment_group", "category", "subcategory", "intent", "priority", "status",
               "sensitivity", "resolution_notes", "created_at", "resolved_at", "is_synthetic",
               "is_reference", "embedding"]


def upsert_sql(table: str, cols: list[str], embed_source: tuple[str, ...] = ()) -> str:
    """INSERT ... ON CONFLICT (id) DO UPDATE. With embed_source set, a NULL incoming embedding
    (a --no-embed load) keeps the stored vector, but only if the embedded text is unchanged,
    so a reload never leaves a stale vector behind."""
    sets = []
    for c in cols:
        if c == "id":
            continue
        if c == "embedding" and embed_source:
            same = " AND ".join(f"{table}.{s} IS NOT DISTINCT FROM EXCLUDED.{s}" for s in embed_source)
            sets.append(f"embedding = CASE WHEN EXCLUDED.embedding IS NULL AND {same} "
                        f"THEN {table}.embedding ELSE EXCLUDED.embedding END")
        else:
            sets.append(f"{c} = EXCLUDED.{c}")
    return (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
            f"ON CONFLICT (id) DO UPDATE SET {', '.join(sets)}")


def check_schema(conn: psycopg.Connection) -> None:
    need = {"tickets": "affected_services", "kb_articles": "related_clusters"}
    for table, column in need.items():
        found = conn.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s",
            (table, column),
        ).fetchone()
        if not found:
            sys.exit(f"database schema is out of date ({table}.{column} missing). Recreate it from "
                     "sql/schema.sql: docker compose down -v && docker compose up -d")


def load(conn: psycopg.Connection, tickets, articles, chunks, ticket_vecs, chunk_vecs,
         reset: bool) -> None:
    if reset:
        conn.execute("TRUNCATE ticket_events, feedback, analyses, kb_chunks, kb_articles, tickets")

    with conn.cursor() as cur:
        cur.executemany(
            upsert_sql("tickets", TICKET_COLS, embed_source=("title", "description", "symptoms")),
            [tuple(t[c] for c in TICKET_COLS[:-1]) + (vec,) for t, vec in zip(tickets, ticket_vecs)],
        )

        art_cols = ["id", "title", "category", "version", "approved", "owner", "sensitivity",
                    "is_synthetic", "related_clusters", "created_at", "updated_at"]
        cur.executemany(upsert_sql("kb_articles", art_cols),
                        [tuple(a[c] for c in art_cols) for a in articles])

        # Upsert chunks, then drop chunks that no longer exist (section merges can change how
        # many chunks an article has).
        cur.executemany(
            upsert_sql("kb_chunks", ["id", "article_id", "section", "text", "embedding"],
                       embed_source=("section", "text")),
            [(c["id"], c["article_id"], c["section"], c["text"], vec) for c, vec in zip(chunks, chunk_vecs)],
        )
        cur.execute("DELETE FROM kb_chunks WHERE article_id = ANY(%s) AND NOT (id = ANY(%s))",
                    ([a["id"] for a in articles], [c["id"] for c in chunks]))


def summary(conn: psycopg.Connection) -> None:
    q = lambda sql: conn.execute(sql).fetchone()  # noqa: E731
    t = q("""SELECT count(*) AS n, count(*) FILTER (WHERE is_reference) AS ref,
                    count(*) FILTER (WHERE embedding IS NOT NULL) AS emb,
                    count(*) FILTER (WHERE sensitivity = 'restricted') AS restricted
             FROM tickets""")
    k = q("""SELECT (SELECT count(*) FROM kb_articles) AS a,
                    (SELECT count(*) FROM kb_articles WHERE approved) AS approved,
                    (SELECT count(*) FROM kb_chunks) AS c,
                    (SELECT count(*) FROM kb_chunks WHERE embedding IS NOT NULL) AS emb""")
    print(f"  tickets      {t['n']} ({t['ref']} reference, {t['restricted']} restricted, {t['emb']} embedded)")
    print(f"  kb_articles  {k['a']} ({k['approved']} approved)")
    print(f"  kb_chunks    {k['c']} ({k['emb']} embedded)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load seed tickets and KB into Postgres.")
    parser.add_argument("--no-embed", action="store_true",
                        help="skip embeddings (fast; keeps any embeddings already stored)")
    parser.add_argument("--reset", action="store_true",
                        help="truncate all data tables before loading")
    args = parser.parse_args()

    settings = get_settings()
    raw_tickets, articles, chunks = read_inputs(settings.seed_dir)
    tickets = prepare_tickets(raw_tickets)
    gate = Counter(t["is_reference"] for t in tickets)
    print(f"read {len(tickets)} tickets "
          f"({gate[True]} pass the quality gate), {len(articles)} KB articles, {len(chunks)} chunks")

    # Check the database before spending time on embeddings.
    with connect() as conn:
        check_schema(conn)

    if args.no_embed:
        ticket_vecs, chunk_vecs = [None] * len(tickets), [None] * len(chunks)
    else:
        print("embedding (first run downloads the model)...")
        ticket_vecs = embed(
            [f"{t['title']}\n{t['description']}\n{t['symptoms'] or ''}".strip() for t in tickets], "tickets")
        titles = {a["id"]: a["title"] for a in articles}
        chunk_vecs = embed(
            [f"{titles[c['article_id']]}\n{c['section']}\n{c['text']}" for c in chunks], "KB chunks")

    start = time.perf_counter()
    with connect() as conn:
        with conn.transaction():
            load(conn, tickets, articles, chunks, ticket_vecs, chunk_vecs, args.reset)
        print(f"loaded in {time.perf_counter() - start:.1f}s")
        summary(conn)


if __name__ == "__main__":
    main()
