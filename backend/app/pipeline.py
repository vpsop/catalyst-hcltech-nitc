"""Analysis pipeline: classify -> duplicates -> resolution draft -> confidence -> store.

analyze() takes a new ticket and the caller's allowed sensitivity levels and returns one
result dict (also stored in analyses.result, so any response can be recreated):

  classification   app/classify.py: neighbour vote, Groq fallback
  similar_tickets  app/retrieval.find_duplicates: any status, so open incidents show up
  recommendation   app/resolution.py: Groq steps citing evidence IDs, checked
  confidence       one level for the whole analysis (rules below)

Confidence:
  LOW     the draft escalates, or classification found nothing (source "none")
  HIGH    the draft is a plain draft, labels came from the neighbour vote without
          needs_review, and the category vote share >= confidence_high_category
  MEDIUM  everything else (LLM-picked labels, steps dropped, extractive draft)
Decision: HIGH -> recommend, MEDIUM -> recommend_with_caution, LOW -> escalate with the
questions for the user, to the predicted assignment group if similar tickets chose it,
otherwise to the service desk for triage.

Stored in one transaction when persist=True:
  tickets        the new ticket as 'open', with predicted labels, sensitivity and embedding,
                 so later tickets can find it as a duplicate
  analyses       input, result, confidence level, decision, model versions
  ticket_events  'created' (when analyze was called) and 'analysed', both assisted=true
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

from app.adapters.embeddings import embed_query
from app.classify import FIELDS, Classification, classify
from app.config import get_settings
from app.db import connect
from app.policy import ticket_sensitivity
from app.resolution import ResolutionDraft, draft_resolution
from app.retrieval import TicketHit, TicketQuery, find_duplicates

DECISIONS = {"HIGH": "recommend", "MEDIUM": "recommend_with_caution", "LOW": "escalate"}
FALLBACK_GROUP = "Service Desk L1"   # an assignment group in the seed data


@dataclass
class TicketInput:
    title: str
    description: str = ""
    symptoms: str | None = None
    service: str | None = None
    environment: str | None = None

    @property
    def query(self) -> TicketQuery:
        return TicketQuery(self.title, self.description, self.symptoms)


# ---------------------------------------------------------------- confidence
def _escalation_group(c: Classification) -> str:
    # Only trust the predicted group when similar tickets chose it; an LLM guess on a
    # vague ticket would misroute it, so that goes to the service desk for triage.
    if c.source == "knn" and c.assignment_group.value:
        return c.assignment_group.value
    return FALLBACK_GROUP


def _confidence(c: Classification, d: ResolutionDraft, duplicates: list[TicketHit]) -> dict:
    s = get_settings()
    by_id = {e.evidence_id: e.similarity or 0.0 for e in d.evidence}
    cited_sims = [by_id[i] for i in d.cited_ids if i in by_id]
    signals = {
        "classification_source": c.source,
        "category_confidence": c.category.confidence,
        "classification_needs_review": c.needs_review,
        "draft_status": d.status,
        "steps_kept": len(d.steps),
        "steps_dropped": len(d.dropped),
        "best_cited_similarity": round(max(cited_sims), 3) if cited_sims else None,
        "top_duplicate_similarity": round(max((h.semantic_similarity or 0.0 for h in duplicates),
                                              default=0.0), 3),
    }

    reasons: list[str] = []
    if d.status == "escalate" or c.source == "none":
        level = "LOW"
        if c.source == "none":
            reasons.append("no similar tickets to classify from")
        reasons += [f"draft: {r}" for r in d.reasons]
    elif (d.status == "draft" and c.source == "knn" and not c.needs_review
          and (c.category.confidence or 0.0) >= s.confidence_high_category):
        level = "HIGH"
        reasons.append(f"labels from similar tickets ({c.category.confidence:.0%} agree on category)")
        reasons += [f"draft: {r}" for r in d.reasons]
    else:
        level = "MEDIUM"
        if c.source == "llm":
            reasons.append("labels chosen by the LLM, not by similar tickets")
        elif c.needs_review:
            reasons.append("classification needs review")
        elif (c.category.confidence or 0.0) < s.confidence_high_category:
            reasons.append(f"only {c.category.confidence or 0.0:.0%} of similar tickets agree on category")
        if d.status != "draft":
            reasons += [f"draft: {r}" for r in d.reasons]

    open_dup = next((h for h in duplicates if h.possible_duplicate and h.status in ("open", "in_progress")),
                    None)
    if open_dup:
        reasons.append(f"possible duplicate of open ticket {open_dup.ticket_id}: consider linking")

    return {
        "level": level,
        "decision": DECISIONS[level],
        "reasons": reasons,
        "signals": signals,
        "clarifying_questions": d.questions if level != "HIGH" else [],
        "escalation_group": _escalation_group(c) if level == "LOW" else None,
        "duplicate_of": open_dup.ticket_id if open_dup else None,
    }


# ------------------------------------------------------------------ result
def _result(analysis_id: str, ticket_id: str | None, t: TicketInput, c: Classification,
            duplicates: list[TicketHit], d: ResolutionDraft, confidence: dict,
            timings: dict) -> dict:
    result = {
        "analysis_id": analysis_id,
        "ticket": {"id": ticket_id, **asdict(t)},
        "classification": {
            **{f: {"label": getattr(c, f).value, "confidence": getattr(c, f).confidence} for f in FIELDS},
            "source": c.source,
            "reason": c.reason,
            "needs_review": c.needs_review,
            "neighbours": [h.ticket_id for h in c.neighbours],
        },
        "similar_tickets": [{
            "ticket_id": h.ticket_id, "title": h.title, "status": h.status,
            "category": h.category, "subcategory": h.subcategory,
            "score": round(h.score, 4),
            "similarity": round(h.semantic_similarity, 3) if h.semantic_similarity is not None else None,
            "is_duplicate": h.possible_duplicate, "match_reasons": h.match_reasons,
        } for h in duplicates],
        "recommendation": {
            "status": d.status, "source": d.source, "summary": d.summary, "reasons": d.reasons,
            "steps": [{"text": st.text, "evidence_ids": st.citations, "support": st.support}
                      for st in d.steps],
            "dropped_steps": [asdict(x) for x in d.dropped],
        },
        "evidence": [{
            **asdict(e),
            "similarity": round(e.similarity, 3) if e.similarity is not None else None,
            "cited": e.evidence_id in d.cited_ids,
        } for e in d.evidence],
        "confidence": confidence,
        "timings_ms": timings,
    }
    return json.loads(json.dumps(result, default=str))   # plain JSON types throughout


# ------------------------------------------------------------------- store
def _store(analysis_id: str, t: TicketInput, c: Classification, result: dict, role: str | None,
           request_id: str | None, created_at: datetime) -> str:
    s = get_settings()
    label = {f: getattr(c, f).value for f in FIELDS}
    with connect() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('tickets.id'))")
        n = conn.execute("SELECT COALESCE(MAX(substring(id FROM 3)::int), 10000) + 1 AS n FROM tickets "
                         "WHERE id ~ '^T-[0-9]+$'").fetchone()["n"]
        ticket_id = f"T-{n}"
        result["ticket"]["id"] = ticket_id
        conn.execute(
            """INSERT INTO tickets (id, title, description, symptoms, affected_services, service,
                   environment, assignment_group, category, subcategory, intent, priority, status,
                   sensitivity, created_at, embedding)
               VALUES (%(id)s, %(title)s, %(description)s, %(symptoms)s, %(services)s, %(service)s,
                   %(environment)s, %(assignment_group)s, %(category)s, %(subcategory)s, %(intent)s,
                   %(priority)s, 'open', %(sensitivity)s, %(created_at)s, %(embedding)s)""",
            {"id": ticket_id, "title": t.title, "description": t.description, "symptoms": t.symptoms,
             "services": [t.service] if t.service else [], "service": t.service,
             "environment": t.environment, **label,
             "sensitivity": ticket_sensitivity(label["category"], label["subcategory"]),
             "created_at": created_at, "embedding": embed_query(t.query.text)},
        )
        conn.execute(
            """INSERT INTO analyses (id, request_id, ticket_id, role, input, result, confidence_level,
                   decision, model_versions)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (analysis_id, request_id, ticket_id, role, Jsonb(asdict(t)), Jsonb(result),
             result["confidence"]["level"], result["confidence"]["decision"],
             Jsonb({"embedding": s.embedding_model, "llm": s.groq_model})),
        )
        conn.execute(
            """INSERT INTO ticket_events (ticket_id, event, assisted, at)
               VALUES (%s, 'created', true, %s), (%s, 'analysed', true, now())""",
            (ticket_id, created_at, ticket_id),
        )
    return ticket_id


# ------------------------------------------------------------- entry point
def analyze(
    ticket: TicketInput,
    allowed_sensitivity: tuple[str, ...] | list[str],
    *,
    role: str | None = None,
    request_id: str | None = None,
    use_llm: bool = True,
    persist: bool = True,
) -> dict:
    """Run the full analysis for a new ticket. With persist=True the ticket, the analysis
    and its events are stored and result["ticket"]["id"] is the new ticket's ID."""
    created_at = datetime.now(timezone.utc)
    analysis_id = str(uuid.uuid4())
    timings: dict[str, int] = {}

    def timed(name, fn, *args, **kwargs):
        start = time.perf_counter()
        out = fn(*args, **kwargs)
        timings[name] = round((time.perf_counter() - start) * 1000)
        return out

    q = ticket.query
    c = timed("classify", classify, q, allowed_sensitivity, use_llm=use_llm)
    duplicates = timed("duplicates", find_duplicates, q, allowed_sensitivity, limit=5)
    d = timed("draft", draft_resolution, q, allowed_sensitivity, use_llm=use_llm)
    confidence = _confidence(c, d, duplicates)
    result = _result(analysis_id, None, ticket, c, duplicates, d, confidence, timings)

    if persist:
        timed("store", _store, analysis_id, ticket, c, result, role, request_id, created_at)
        result["timings_ms"] = timings
    return result
