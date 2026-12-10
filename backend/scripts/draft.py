"""Draft a resolution for a ticket from the command line.

Run from backend/:
  uv run python -m scripts.draft "account locked after password change"
  uv run python -m scripts.draft "vpn certificate error" --description "GlobalProtect says the gateway certificate is invalid"
  uv run python -m scripts.draft "laptop stolen" --sensitivity public internal restricted
  uv run python -m scripts.draft "outlook crashes" --no-llm
"""

from __future__ import annotations

import argparse
import textwrap

from app.resolution import draft_resolution
from app.retrieval import SENSITIVITY_LEVELS, TicketQuery


def _wrap(text: str, indent: str) -> str:
    return textwrap.fill(text, 100, initial_indent=indent, subsequent_indent=indent)


def main() -> None:
    p = argparse.ArgumentParser(description="Draft resolution steps backed by evidence.")
    p.add_argument("title")
    p.add_argument("--description", default="")
    p.add_argument("--sensitivity", nargs="+", default=["public", "internal"], choices=SENSITIVITY_LEVELS)
    p.add_argument("--no-llm", action="store_true", help="extractive draft only")
    args = p.parse_args()

    d = draft_resolution(TicketQuery(args.title, args.description), args.sensitivity,
                         use_llm=not args.no_llm)
    print(f"status: {d.status.upper()}  (source: {d.source})")
    for r in d.reasons:
        print(f"  - {r}")
    if d.summary:
        print("\nsummary:\n" + _wrap(d.summary, "  "))
    if d.steps:
        print("\nsteps:")
        for n, st in enumerate(d.steps, 1):
            print(_wrap(f"{n}. {st.text}  [{', '.join(st.citations)}]  (support {st.support:.2f})", "  "))
    if d.dropped:
        print("\ndropped:")
        for st in d.dropped:
            print(_wrap(f"x {st.text}  [{', '.join(st.citations)}] -- {st.reason}", "  "))
    if d.questions:
        print("\nask the user:")
        for q in d.questions:
            print(_wrap(f"? {q}", "  "))
    if d.evidence:
        print("\nevidence shown to the model:")
        for i in d.evidence:
            mark = "*" if i.evidence_id in d.cited_ids else " "
            print(f"  {mark} {i.evidence_id:10} {i.similarity:.2f}  {i.title[:80]}")


if __name__ == "__main__":
    main()
