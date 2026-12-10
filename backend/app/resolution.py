"""Resolution draft: Groq writes steps from retrieved evidence, then every step is checked.

1. find_evidence (app/retrieval.py) returns quality-gated resolved tickets and approved KB
   chunks the caller may see. Only hits with semantic similarity >= evidence_min_similarity
   are passed on; if none are left the ticket is escalated without calling the LLM.
2. One Groq call (JSON mode). The model sees only that evidence, each item labelled with its
   real ID (T-10144, KB-016#5), and must cite IDs on every step. It can also say the evidence
   does not cover the problem and list what to ask the user.
3. Every step is checked:
     - cited IDs that were not supplied are removed; a step left with no citation is dropped
     - a step whose content words barely appear in the evidence it cites is dropped
       (support < step_min_support), since nothing backs it up
4. Status:
     escalate      no usable evidence, the best evidence the steps cite is below
                   evidence_strong_similarity,
                   the model says it is insufficient, or no step survived. Any surviving
                   steps are kept as leads for the analyst, not as a recommendation.
     needs_review  some steps were dropped, or the LLM failed and the draft is extractive
     draft         every step is cited and supported

Restricted content: evidence is filtered by allowed_sensitivity in SQL before the LLM sees
it, and the output can only cite IDs from that evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.adapters.llm import chat_json
from app.config import get_settings
from app.retrieval import Evidence, KBHit, TicketFilters, TicketHit, TicketQuery, find_evidence

_WORD = re.compile(r"[a-z0-9][a-z0-9.\-_/]*[a-z0-9]|[a-z0-9]")
_STOP = frozenset("""
a an and are as at be been but by can check do does for from has have if in into is it its
make may not of on or the then this that to use user users using was were when which will
with you your their they them also any all should ensure confirm verify try again sure
""".split())


@dataclass
class EvidenceItem:
    evidence_id: str            # T-xxxxx or KB-xxx#n
    source_type: str            # "ticket" or "kb"
    title: str
    excerpt: str                # what the LLM saw and what the analyst is shown
    similarity: float | None
    match_reasons: list[str]


@dataclass
class Step:
    text: str
    citations: list[str]
    support: float              # share of the step's content words found in its cited evidence


@dataclass
class DroppedStep:
    text: str
    citations: list[str]
    reason: str


@dataclass
class ResolutionDraft:
    status: str                 # "draft", "needs_review" or "escalate"
    reasons: list[str]          # why that status
    summary: str
    steps: list[Step]
    dropped: list[DroppedStep]
    questions: list[str]        # what to ask the user when evidence is missing
    evidence: list[EvidenceItem]
    source: str                 # "llm", "extractive" or "none"
    cited_ids: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ evidence
def _ticket_item(h: TicketHit) -> EvidenceItem:
    return EvidenceItem(h.ticket_id, "ticket", h.title, (h.resolution_notes or "").strip(),
                        h.semantic_similarity, h.match_reasons)


def _kb_item(h: KBHit) -> EvidenceItem:
    title = f"{h.article_title} > {h.section}" if h.section else h.article_title
    return EvidenceItem(h.chunk_id, "kb", title, h.text.strip(), h.semantic_similarity, h.match_reasons)


def _usable(ev: Evidence, min_sim: float) -> list[EvidenceItem]:
    items = [_ticket_item(h) for h in ev.tickets] + [_kb_item(h) for h in ev.kb]
    items = [i for i in items if i.excerpt and i.similarity is not None and i.similarity >= min_sim]
    return sorted(items, key=lambda i: -(i.similarity or 0.0))


# ----------------------------------------------------------------------- LLM
SYSTEM = (
    "You draft resolution steps for an IT service-desk analyst. Use ONLY the evidence given: "
    "resolved past tickets (IDs like T-10144) and knowledge-base sections (IDs like KB-016#5). "
    "Every step must cite the evidence IDs it comes from. Do not add steps, commands, "
    "hostnames or settings that the evidence does not contain. If the evidence is about a "
    "different problem, say so instead of stretching it.\n"
    'Reply with a JSON object only: {"summary": "one sentence on the likely cause", '
    '"steps": [{"text": "one concrete action", "citations": ["T-10144"]}], '
    '"evidence_sufficient": true, '
    '"questions": ["what to ask the user if information is missing"]}\n'
    "Give 1 to 6 steps in the order an analyst would do them. If evidence_sufficient is "
    "false, steps may be empty."
)


def _user_prompt(query: TicketQuery, items: list[EvidenceItem], excerpt_chars: int) -> str:
    blocks = []
    for i in items:
        kind = "resolved ticket" if i.source_type == "ticket" else "KB section"
        blocks.append(f"[{i.evidence_id}] ({kind}) {i.title}\n{i.excerpt[:excerpt_chars]}")
    return f"New ticket:\n{query.text}\n\nEvidence:\n\n" + "\n\n".join(blocks)


# ------------------------------------------------------------------- checks
def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 2}


def _support(step: str, cited: list[EvidenceItem]) -> float:
    words = _words(step)
    if not words:
        return 0.0
    source = set()
    for i in cited:
        source |= _words(i.title + " " + i.excerpt)
    # count a word as present if it or its 5-letter stem appears ("reset" ~ "resetting")
    stems = {w[:5] for w in source}
    return sum(1 for w in words if w in source or w[:5] in stems) / len(words)


def _check(raw_steps, items: list[EvidenceItem], min_support: float) -> tuple[list[Step], list[DroppedStep]]:
    by_id = {i.evidence_id: i for i in items}
    kept, dropped = [], []
    for raw in raw_steps if isinstance(raw_steps, list) else []:
        if not isinstance(raw, dict):
            continue
        text = str(raw.get("text") or "").strip()
        cites = raw.get("citations") if isinstance(raw.get("citations"), list) else []
        cites = [str(c).strip().strip("[]") for c in cites]
        if not text:
            continue
        valid = list(dict.fromkeys(c for c in cites if c in by_id))
        unknown = [c for c in cites if c not in by_id]
        if not valid:
            reason = ("cites evidence that was not supplied: " + ", ".join(unknown)) if unknown \
                else "no citation"
            dropped.append(DroppedStep(text, cites, reason))
            continue
        support = round(_support(text, [by_id[c] for c in valid]), 2)
        if support < min_support:
            dropped.append(DroppedStep(text, valid, f"cited evidence does not back it (support {support:.2f})"))
            continue
        kept.append(Step(text, valid, support))
    return kept, dropped


# --------------------------------------------------------------- entry point
def _extractive(items: list[EvidenceItem], why: str) -> ResolutionDraft:
    top = items[:2]
    steps = [Step(f"Follow the resolution in {i.evidence_id}: {i.excerpt[:300]}", [i.evidence_id], 1.0)
             for i in top]
    return ResolutionDraft("needs_review", [why, "extractive draft: past resolutions quoted, not adapted"],
                           "", steps, [], [], items, "extractive", [i.evidence_id for i in top])


def draft_resolution(
    query: TicketQuery,
    allowed_sensitivity: tuple[str, ...] | list[str],
    *,
    filters: TicketFilters | None = None,
    exclude_id: str | None = None,
    evidence: Evidence | None = None,
    use_llm: bool = True,
) -> ResolutionDraft:
    """Draft resolution steps for a ticket, each step citing the evidence that backs it."""
    s = get_settings()
    if evidence is None:
        evidence = find_evidence(query, allowed_sensitivity, filters=filters, exclude_id=exclude_id,
                                 ticket_limit=s.draft_ticket_evidence, kb_limit=s.draft_kb_evidence)
    items = _usable(evidence, s.evidence_min_similarity)

    if not items:
        return ResolutionDraft(
            "escalate", [f"no resolved ticket or KB section with similarity >= {s.evidence_min_similarity:.2f}"],
            "", [], [], [], [], "none")
    if not use_llm:
        return _extractive(items, "LLM disabled")

    try:
        data = chat_json(SYSTEM, _user_prompt(query, items, s.evidence_excerpt_chars))
    except Exception as e:  # LLM down, no key, bad JSON
        return _extractive(items, f"LLM failed ({type(e).__name__}: {e})")

    steps, dropped = _check(data.get("steps"), items, s.step_min_support)
    questions = [str(q).strip() for q in data.get("questions") or [] if str(q).strip()]
    summary = str(data.get("summary") or "").strip()
    # strength of what the steps actually rest on, not of the best hit overall
    sims = {i.evidence_id: i.similarity or 0.0 for i in items}
    best = max((sims[c] for st in steps for c in st.citations), default=items[0].similarity or 0.0)

    reasons = []
    if best < s.evidence_strong_similarity:
        what = "best cited evidence" if steps else "best evidence"
        reasons.append(f"{what} similarity {best:.2f} < {s.evidence_strong_similarity:.2f}"
                       + ("; steps are leads only" if steps else ""))
    if data.get("evidence_sufficient") is False:
        reasons.append("the model says the evidence does not cover this problem")
    if not steps:
        reasons.append("no step survived the citation check")
    if reasons:
        status = "escalate"
    else:
        if dropped:
            reasons.append(f"{len(dropped)} of {len(steps) + len(dropped)} steps dropped as unsupported")
        status = "needs_review" if reasons else "draft"
        if status == "draft":
            reasons.append(f"all {len(steps)} steps cited and supported; best cited evidence similarity {best:.2f}")

    cited = list(dict.fromkeys(c for st in steps for c in st.citations))
    return ResolutionDraft(status, reasons, summary, steps, dropped, questions, items, "llm", cited)
