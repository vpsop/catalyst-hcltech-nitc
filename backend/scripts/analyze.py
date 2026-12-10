"""Run the full analysis pipeline on a ticket from the command line.

Run from backend/:
  uv run python -m scripts.analyze "account locked after password change"
  uv run python -m scripts.analyze "vpn certificate error" --description "..." --service GlobalProtect
  uv run python -m scripts.analyze "laptop stolen" --sensitivity public internal restricted
  uv run python -m scripts.analyze "outlook crashes" --dry-run      # don't store anything
  uv run python -m scripts.analyze "outlook crashes" --json         # print the full result
"""

from __future__ import annotations

import argparse
import json
import textwrap

from app.classify import FIELDS
from app.pipeline import TicketInput, analyze
from app.retrieval import SENSITIVITY_LEVELS


def _wrap(text: str, indent: str = "  ") -> str:
    return textwrap.fill(text, 100, initial_indent=indent, subsequent_indent=indent + "  ")


def main() -> None:
    p = argparse.ArgumentParser(description="Analyse a ticket: classify, duplicates, draft, confidence.")
    p.add_argument("title")
    p.add_argument("--description", default="")
    p.add_argument("--symptoms")
    p.add_argument("--service")
    p.add_argument("--environment")
    p.add_argument("--sensitivity", nargs="+", default=["public", "internal"], choices=SENSITIVITY_LEVELS)
    p.add_argument("--no-llm", action="store_true", help="never call the LLM")
    p.add_argument("--dry-run", action="store_true", help="don't store the ticket or the analysis")
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = p.parse_args()

    t = TicketInput(args.title, args.description, args.symptoms, args.service, args.environment)
    r = analyze(t, args.sensitivity, role="cli", use_llm=not args.no_llm, persist=not args.dry_run)
    if args.json:
        print(json.dumps(r, indent=2))
        return

    conf, cls, rec = r["confidence"], r["classification"], r["recommendation"]
    print(f"ticket {r['ticket']['id'] or '(not stored)'}   analysis {r['analysis_id']}")
    print(f"\nCONFIDENCE {conf['level']} -> {conf['decision']}"
          + (f"  (escalate to {conf['escalation_group']})" if conf["escalation_group"] else ""))
    for reason in conf["reasons"]:
        print(_wrap(f"- {reason}"))

    print(f"\nclassification ({cls['source']}{', needs review' if cls['needs_review'] else ''}):")
    for f in FIELDS:
        c = cls[f]["confidence"]
        print(f"  {f:17} {cls[f]['label']}" + (f"  ({c:.0%})" if c is not None else ""))

    print("\nsimilar tickets:")
    for h in r["similar_tickets"]:
        sim = f"{h['similarity']:.2f}" if h["similarity"] is not None else "  - "
        print(f"  {'DUP?' if h['is_duplicate'] else '    '} {h['ticket_id']}  {sim}  [{h['status']}] {h['title'][:70]}")

    print(f"\nrecommendation ({rec['status']}, {rec['source']}):")
    if rec["summary"]:
        print(_wrap(rec["summary"]))
    for n, st in enumerate(rec["steps"], 1):
        print(_wrap(f"{n}. {st['text']}  [{', '.join(st['evidence_ids'])}]"))
    for st in rec["dropped_steps"]:
        print(_wrap(f"x {st['text']} -- {st['reason']}"))
    if conf["clarifying_questions"]:
        print("\nask the user:")
        for q in conf["clarifying_questions"]:
            print(_wrap(f"? {q}"))

    print("\ntimings (ms): " + ", ".join(f"{k} {v}" for k, v in r["timings_ms"].items()))


if __name__ == "__main__":
    main()
