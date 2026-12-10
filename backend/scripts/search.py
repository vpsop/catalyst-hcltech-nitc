"""Try retrieval from the command line.

Run from backend/:
  uv run python -m scripts.search "account locked after password change"
  uv run python -m scripts.search "vpn certificate error" --mode evidence
  uv run python -m scripts.search "laptop stolen" --sensitivity public internal restricted
  uv run python -m scripts.search "outlook crashes" --category "Email & Collaboration" --status open in_progress
"""

from __future__ import annotations

import argparse
import textwrap

from app.retrieval import SENSITIVITY_LEVELS, TicketFilters, TicketHit, TicketQuery, find_duplicates, find_evidence


def show_tickets(hits: list[TicketHit]) -> None:
    if not hits:
        print("  (no tickets)")
    for h in hits:
        flag = "DUP? " if h.possible_duplicate else "     "
        print(f"  {flag}{h.ticket_id}  {h.score:.4f}  [{h.status}] {h.title}")
        print(f"        {h.category} / {h.subcategory} | {'; '.join(h.match_reasons)}")


def main() -> None:
    p = argparse.ArgumentParser(description="Hybrid ticket / KB search.")
    p.add_argument("query", help="ticket title or free text")
    p.add_argument("--description", default="")
    p.add_argument("--mode", choices=["duplicates", "evidence"], default="duplicates")
    p.add_argument("--sensitivity", nargs="+", default=["public", "internal"], choices=SENSITIVITY_LEVELS)
    p.add_argument("--category")
    p.add_argument("--status", nargs="+")
    p.add_argument("--service")
    p.add_argument("--limit", type=int, default=8)
    args = p.parse_args()

    query = TicketQuery(title=args.query, description=args.description)
    filters = TicketFilters(category=args.category, status=args.status, service=args.service)

    if args.mode == "duplicates":
        print(f"duplicates for: {args.query}")
        show_tickets(find_duplicates(query, args.sensitivity, filters=filters, limit=args.limit))
        return

    ev = find_evidence(query, args.sensitivity, filters=filters,
                       ticket_limit=args.limit, kb_limit=args.limit)
    print(f"evidence for: {args.query}\nresolved tickets:")
    show_tickets(ev.tickets)
    for h in ev.tickets[:3]:
        print(textwrap.indent(textwrap.fill(f"{h.ticket_id}: {h.resolution_notes}", 100), "        "))
    print("KB chunks:")
    if not ev.kb:
        print("  (no KB chunks)")
    for k in ev.kb:
        print(f"  {k.chunk_id:9} {k.score:.4f}  {k.article_title} > {k.section}")
        print(f"        {'; '.join(k.match_reasons)}")


if __name__ == "__main__":
    main()
