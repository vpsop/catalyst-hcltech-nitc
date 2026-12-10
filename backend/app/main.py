"""FastAPI app. Run from backend/:  uv run uvicorn app.main:app --reload

Callers send X-Role (analyst | security); it decides which sensitivity levels they may
see. There is no login: the prototype trusts the header.

Endpoints are plain `def`: the pipeline blocks on the embedding model, Postgres and
Groq, so FastAPI runs them in its thread pool.
"""

from __future__ import annotations

import json
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app import services
from app.adapters.embeddings import embed_query, get_embedder
from app.classify import get_taxonomy
from app.config import get_settings
from app.db import connect
from app.pipeline import TicketInput, analyze
from app.policy import DEFAULT_ROLE, ROLES
from app.retrieval import TicketFilters, list_tickets, search_tickets
from app.schemas import AnalyzeRequest, FeedbackRequest, ResolveRequest

log = logging.getLogger("ticket_assistant")


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_embedder()                     # load the model once, not on the first request
    try:
        get_taxonomy()
    except Exception as e:             # DB down or empty: requests will report it
        log.warning("taxonomy not loaded at startup: %s", e)
    yield


app = FastAPI(title="IT Ticket Analysis & Resolution Assistant", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(psycopg.OperationalError)
def db_unavailable(request: Request, exc: psycopg.OperationalError):
    return JSONResponse(status_code=503, content={"detail": "database unavailable"})


# ------------------------------------------------------------------ caller
class Caller:
    def __init__(self, role: str, request_id: str):
        self.role = role
        self.allowed = ROLES[role]
        self.request_id = request_id


def caller(x_role: Annotated[str | None, Header()] = None,
           x_request_id: Annotated[str | None, Header()] = None) -> Caller:
    role = (x_role or DEFAULT_ROLE).strip().lower()
    if role not in ROLES:
        raise HTTPException(400, f"unknown X-Role {x_role!r}; use one of {list(ROLES)}")
    return Caller(role, x_request_id or str(uuid.uuid4()))


CallerDep = Annotated[Caller, Depends(caller)]


# --------------------------------------------------------------- endpoints
@app.get("/health")
def health():
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        db = "ok"
    except psycopg.OperationalError:
        db = "unavailable"
    return {"status": "ok", "database": db, "llm_configured": get_settings().groq_api_key is not None}


@app.get("/taxonomy")
def taxonomy():
    tax = get_taxonomy()
    return {"categories": {c: {"subcategories": tax.subcategories[c], "assignment_groups": tax.groups.get(c, ())}
                           for c in tax.categories},
            "intents": ["Incident", "Service Request", "Question", "Change Request"],
            "priorities": ["P1", "P2", "P3", "P4"],
            "roles": list(ROLES)}


@app.post("/analyze")
def analyze_ticket(body: AnalyzeRequest, who: CallerDep,
                   dry_run: Annotated[bool, Query(description="don't store anything")] = False):
    ticket = TicketInput(body.title.strip(), body.description.strip(), body.symptoms,
                         body.service, body.environment)
    return analyze(ticket, who.allowed, role=who.role, request_id=who.request_id, persist=not dry_run)


@app.post("/feedback", status_code=201)
def feedback(body: FeedbackRequest, who: CallerDep):
    try:
        return services.add_feedback(body, who.allowed)
    except services.NotFound as e:
        raise HTTPException(404, str(e))


@app.get("/tickets/search")
def ticket_search(
    who: CallerDep,
    q: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    status: Annotated[list[str] | None, Query()] = None,
    service: str | None = None,
    environment: str | None = None,
    assignment_group: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
):
    """With q: hybrid search ranked by relevance. Without q: filtered list, newest first."""
    filters = TicketFilters(category=category, subcategory=subcategory, status=status, service=service,
                            environment=environment, assignment_group=assignment_group,
                            created_from=created_from, created_to=created_to)
    if not q or not q.strip():
        return {"mode": "list", "results": list_tickets(who.allowed, filters=filters, limit=limit)}
    hits = search_tickets(q, embed_query(q), who.allowed, filters=filters, limit=limit)
    return {"mode": "search", "results": [{
        "ticket_id": h.ticket_id, "title": h.title, "status": h.status, "category": h.category,
        "subcategory": h.subcategory, "intent": h.intent, "priority": h.priority, "service": h.service,
        "assignment_group": h.assignment_group, "created_at": h.created_at, "resolved_at": h.resolved_at,
        "score": round(h.score, 4),
        "similarity": round(h.semantic_similarity, 3) if h.semantic_similarity is not None else None,
        "match_reasons": h.match_reasons,
    } for h in hits]}


@app.get("/tickets/{ticket_id}")
def ticket_detail(ticket_id: str, who: CallerDep):
    try:
        return services.get_ticket(ticket_id, who.allowed)
    except services.NotFound as e:
        raise HTTPException(404, str(e))


@app.post("/tickets/{ticket_id}/resolve")
def resolve(ticket_id: str, body: ResolveRequest, who: CallerDep):
    try:
        return services.resolve_ticket(ticket_id, body, who.allowed)
    except services.NotFound as e:
        raise HTTPException(404, str(e))
    except services.Conflict as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/metrics/mttr")
def metrics_mttr():
    return services.mttr()


@app.get("/audit/export")
def audit_export(who: CallerDep, limit: Annotated[int, Query(ge=1, le=10000)] = 1000):
    """JSON Lines: one analysis per line with its input, result, decision and feedback."""
    rows = services.audit_records(who.allowed, limit)
    lines = (json.dumps(r, default=str) + "\n" for r in rows)
    return StreamingResponse(lines, media_type="application/x-ndjson",
                             headers={"Content-Disposition": "attachment; filename=audit.jsonl"})
