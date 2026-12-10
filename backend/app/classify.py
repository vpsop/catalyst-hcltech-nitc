"""Ticket classification: neighbour vote first, LLM fallback.

1. Search resolved/closed tickets similar to the new ticket (hybrid search, app/retrieval.py).
   A hit counts as a neighbour when its semantic similarity >= knn_min_similarity.
2. If there are at least knn_min_neighbours and their similarity-weighted category vote
   reaches knn_min_agreement, the vote is the answer:
     category                     weighted vote over all neighbours
     subcategory, assignment_group weighted vote over neighbours in the winning category
     intent, priority             weighted vote over all neighbours
   Each field's confidence is the winning share of the vote weight.
3. Otherwise Groq classifies the ticket against the taxonomy taken from the database.
   Its answer is checked against that taxonomy and retried once if it is invalid.
   If the LLM is unavailable, a weak vote is returned with needs_review=True.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

from app.adapters.llm import LLMError, chat_json
from app.config import get_settings
from app.db import connect
from app.retrieval import TicketFilters, TicketHit, TicketQuery, find_duplicates

INTENTS = ("Incident", "Service Request", "Question", "Change Request")
PRIORITIES = ("P1", "P2", "P3", "P4")
FIELDS = ("category", "subcategory", "intent", "priority", "assignment_group")


@dataclass
class Prediction:
    value: str | None
    confidence: float | None = None    # vote share for the neighbour vote; None from the LLM


@dataclass
class Classification:
    category: Prediction
    subcategory: Prediction
    intent: Prediction
    priority: Prediction
    assignment_group: Prediction
    source: str                         # "knn", "llm" or "none"
    reason: str                         # why that source was used
    needs_review: bool = False
    neighbours: list[TicketHit] = field(default_factory=list)


# ------------------------------------------------------------------ taxonomy
@dataclass(frozen=True)
class Taxonomy:
    subcategories: dict[str, tuple[str, ...]]      # category -> subcategories
    groups: dict[str, tuple[str, ...]]             # category -> assignment groups

    @property
    def categories(self) -> tuple[str, ...]:
        return tuple(sorted(self.subcategories))


@lru_cache
def get_taxonomy() -> Taxonomy:
    """Valid label combinations, as used by the tickets in the database."""
    subs: dict[str, set[str]] = defaultdict(set)
    groups: dict[str, set[str]] = defaultdict(set)
    with connect() as conn:
        for r in conn.execute("SELECT DISTINCT category, subcategory, assignment_group FROM tickets "
                              "WHERE category IS NOT NULL").fetchall():
            if r["subcategory"]:
                subs[r["category"]].add(r["subcategory"])
            if r["assignment_group"]:
                groups[r["category"]].add(r["assignment_group"])
    if not subs:
        raise RuntimeError("no labelled tickets in the database; run scripts.ingest first")
    return Taxonomy({c: tuple(sorted(s)) for c, s in subs.items()},
                    {c: tuple(sorted(g)) for c, g in groups.items()})


# --------------------------------------------------------------- neighbours
def _vote(hits: list[TicketHit], attr: str) -> Prediction:
    weights: dict[str, float] = defaultdict(float)
    for h in hits:
        value = getattr(h, attr)
        if value:
            weights[value] += h.semantic_similarity or 0.0
    total = sum(weights.values())
    if not total:
        return Prediction(None)
    best = max(weights, key=lambda v: (weights[v], v))
    return Prediction(best, round(weights[best] / total, 3))


def _knn(neighbours: list[TicketHit], reason: str, needs_review: bool = False) -> Classification:
    category = _vote(neighbours, "category")
    same = [h for h in neighbours if h.category == category.value]
    return Classification(
        category=category,
        subcategory=_vote(same, "subcategory"),
        intent=_vote(neighbours, "intent"),
        priority=_vote(neighbours, "priority"),
        assignment_group=_vote(same, "assignment_group"),
        source="knn", reason=reason, needs_review=needs_review, neighbours=neighbours,
    )


# ----------------------------------------------------------------------- LLM
def _system_prompt(tax: Taxonomy) -> str:
    lines = []
    for c in tax.categories:
        lines.append(f"- {c}\n    subcategories: {', '.join(tax.subcategories[c])}"
                     f"\n    assignment groups: {', '.join(tax.groups.get(c, ()))}")
    return (
        "You classify IT service-desk tickets. Choose labels only from this taxonomy; "
        "the subcategory and assignment group must belong to the chosen category.\n"
        + "\n".join(lines)
        + f"\nintent: one of {', '.join(INTENTS)}"
        + "\npriority: P1 (outage or many users blocked), P2 (one team or a key user blocked), "
          "P3 (one user impaired, workaround exists), P4 (question or minor request)"
        + '\nReply with a JSON object only: {"category": "...", "subcategory": "...", '
          '"intent": "...", "priority": "...", "assignment_group": "...", "reason": "one short sentence"}'
    )


def _user_prompt(query: TicketQuery, hints: list[TicketHit]) -> str:
    text = f"Ticket:\n{query.text}"
    if hints:
        text += "\n\nLoosely similar past tickets (may be unrelated):\n" + "\n".join(
            f"- {h.title} -> {h.category} / {h.subcategory}" for h in hints[:5])
    return text


def _validate(data: dict, tax: Taxonomy) -> list[str]:
    errors = []
    cat = data.get("category")
    if cat not in tax.subcategories:
        return [f"category {cat!r} is not one of {list(tax.categories)}"]
    if data.get("subcategory") not in tax.subcategories[cat]:
        errors.append(f"subcategory {data.get('subcategory')!r} is not valid for {cat}: "
                      f"{list(tax.subcategories[cat])}")
    if data.get("assignment_group") not in tax.groups.get(cat, ()):
        errors.append(f"assignment_group {data.get('assignment_group')!r} is not valid for {cat}: "
                      f"{list(tax.groups.get(cat, ()))}")
    if data.get("intent") not in INTENTS:
        errors.append(f"intent must be one of {list(INTENTS)}")
    if data.get("priority") not in PRIORITIES:
        errors.append(f"priority must be one of {list(PRIORITIES)}")
    return errors


def _llm(query: TicketQuery, hints: list[TicketHit], reason: str) -> Classification:
    tax = get_taxonomy()
    system, user = _system_prompt(tax), _user_prompt(query, hints)
    data = chat_json(system, user)
    errors = _validate(data, tax)
    if errors:  # one retry with the problems spelled out
        data = chat_json(system, user + "\n\nYour previous answer was invalid: "
                         + "; ".join(errors) + ". Answer again.")
        errors = _validate(data, tax)
        if errors:
            raise LLMError("invalid classification after retry: " + "; ".join(errors))
    llm_reason = str(data.get("reason") or "").strip()
    return Classification(
        **{f: Prediction(data[f]) for f in FIELDS},
        source="llm", reason=reason + (f" LLM: {llm_reason}" if llm_reason else ""),
        neighbours=hints,
    )


# --------------------------------------------------------------- entry point
def classify(query: TicketQuery, allowed_sensitivity: tuple[str, ...] | list[str],
             *, exclude_id: str | None = None, use_llm: bool = True) -> Classification:
    """Predict category, subcategory, intent, priority and assignment group for a ticket.
    Neighbours are limited to the sensitivity levels the caller may see."""
    s = get_settings()
    hits = find_duplicates(query, allowed_sensitivity, exclude_id=exclude_id, limit=s.knn_neighbours,
                           filters=TicketFilters(status=["resolved", "closed"]))
    neighbours = [h for h in hits
                  if h.semantic_similarity is not None and h.semantic_similarity >= s.knn_min_similarity]

    if len(neighbours) >= s.knn_min_neighbours:
        result = _knn(neighbours, "")
        share = result.category.confidence or 0.0
        if share >= s.knn_min_agreement:
            result.reason = (f"{len(neighbours)} similar resolved tickets; "
                             f"{share:.0%} of the vote for {result.category.value}")
            return result
        why = f"similar tickets disagree (top category has {share:.0%} of the vote)"
    else:
        why = (f"only {len(neighbours)} similar resolved ticket(s) at similarity "
               f">= {s.knn_min_similarity:.2f}")

    if use_llm:
        try:
            return _llm(query, neighbours or hits, why + ".")
        except Exception as e:  # LLM down, no key, bad output: fall back below
            why += f"; LLM failed ({type(e).__name__}: {e})"
    else:
        why += "; LLM disabled"

    if neighbours:
        return _knn(neighbours, why + "; using the weak vote", needs_review=True)
    return Classification(**{f: Prediction(None) for f in FIELDS}, source="none",
                          reason=why, needs_review=True, neighbours=hits)
