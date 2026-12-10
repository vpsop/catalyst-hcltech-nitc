"""Classify a ticket from the command line.

Run from backend/:
  uv run python -m scripts.classify "account locked after password change"
  uv run python -m scripts.classify "printer on floor 3 jams" --description "paper jam every few pages"
  uv run python -m scripts.classify "laptop stolen" --sensitivity public internal restricted
  uv run python -m scripts.classify "something odd" --no-llm
"""

from __future__ import annotations

import argparse

from app.classify import FIELDS, classify
from app.retrieval import SENSITIVITY_LEVELS, TicketQuery


def main() -> None:
    p = argparse.ArgumentParser(description="Classify a ticket (neighbour vote, LLM fallback).")
    p.add_argument("title")
    p.add_argument("--description", default="")
    p.add_argument("--sensitivity", nargs="+", default=["public", "internal"], choices=SENSITIVITY_LEVELS)
    p.add_argument("--no-llm", action="store_true", help="never call the LLM")
    args = p.parse_args()

    c = classify(TicketQuery(args.title, args.description), args.sensitivity, use_llm=not args.no_llm)
    print(f"source: {c.source}{'  (needs review)' if c.needs_review else ''}")
    print(f"reason: {c.reason}")
    for f in FIELDS:
        pred = getattr(c, f)
        conf = f"  ({pred.confidence:.0%})" if pred.confidence is not None else ""
        print(f"  {f:17} {pred.value}{conf}")
    if c.neighbours:
        print("neighbours:")
        for h in c.neighbours:
            sim = f"{h.semantic_similarity:.2f}" if h.semantic_similarity is not None else "  - "
            print(f"  {h.ticket_id}  {sim}  {h.category} / {h.subcategory}  {h.title}")


if __name__ == "__main__":
    main()
