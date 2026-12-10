"""Database work behind the API: ticket detail, resolve, feedback, MTTR, audit export.

Every read takes the caller's allowed sensitivity levels; a ticket the caller may not see
is reported as not found, so its existence is not revealed.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.classify import get_taxonomy
from app.db import connect
from app.policy import passes_quality_gate, ticket_sensitivity
from app.schemas import FeedbackRequest, ResolveRequest


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


_TICKET_COLUMNS = """id, title, description, symptoms, affected_services, service, environment,
    assignment_group, category, subcategory, intent, priority, status, sensitivity,
    resolution_notes, created_at, resolved_at, is_synthetic, is_reference"""


# ------------------------------------------------------------------ tickets
def get_ticket(ticket_id: str, allowed: tuple[str, ...]) -> dict:
    with connect() as conn:
        ticket = conn.execute(f"SELECT {_TICKET_COLUMNS} FROM tickets WHERE id = %s AND sensitivity = ANY(%s)",
                              (ticket_id, list(allowed))).fetchone()
        if not ticket:
            raise NotFound(f"ticket {ticket_id} not found")
        events = conn.execute("SELECT event, assisted, at FROM ticket_events WHERE ticket_id = %s ORDER BY at, id",
                              (ticket_id,)).fetchall()
        analyses = conn.execute(
            """SELECT id::text AS analysis_id, confidence_level, decision, created_at
               FROM analyses WHERE ticket_id = %s ORDER BY created_at DESC""", (ticket_id,)).fetchall()
        latest = conn.execute(
            "SELECT result FROM analyses WHERE ticket_id = %s ORDER BY created_at DESC LIMIT 1",
            (ticket_id,)).fetchone()
    return {"ticket": ticket, "events": events, "analyses": analyses,
            "latest_analysis": latest["result"] if latest else None}


def _check_labels(labels: dict) -> None:
    tax = get_taxonomy()
    cat = labels["category"]
    if cat not in tax.subcategories:
        raise ValueError(f"category must be one of {list(tax.categories)}")
    if labels["subcategory"] and labels["subcategory"] not in tax.subcategories[cat]:
        raise ValueError(f"subcategory must be one of {list(tax.subcategories[cat])}")
    if labels["assignment_group"] and labels["assignment_group"] not in tax.groups.get(cat, ()):
        raise ValueError(f"assignment_group must be one of {list(tax.groups.get(cat, ()))}")


def resolve_ticket(ticket_id: str, req: ResolveRequest, allowed: tuple[str, ...]) -> dict:
    """Close out a ticket. A resolved ticket whose notes pass the quality gate becomes
    evidence for future tickets (is_reference); its embedding is already stored."""
    with connect() as conn, conn.transaction():
        t = conn.execute(f"SELECT {_TICKET_COLUMNS} FROM tickets WHERE id = %s AND sensitivity = ANY(%s) "
                         "FOR UPDATE", (ticket_id, list(allowed))).fetchone()
        if not t:
            raise NotFound(f"ticket {ticket_id} not found")
        if t["status"] in ("resolved", "closed"):
            raise Conflict(f"ticket {ticket_id} is already {t['status']}")

        fields = ("category", "subcategory", "intent", "priority", "assignment_group")
        labels = {f: getattr(req, f) or t[f] for f in fields}
        if labels["category"] != t["category"] and not req.subcategory:
            labels["subcategory"] = None           # old subcategory belongs to the old category
        if labels["category"] != t["category"] and not req.assignment_group:
            labels["assignment_group"] = None
        if labels["category"]:
            _check_labels(labels)

        notes = req.resolution_notes.strip()
        is_reference = passes_quality_gate(req.status, notes)
        sensitivity = ticket_sensitivity(labels["category"], labels["subcategory"])
        if t["sensitivity"] == "restricted":
            sensitivity = "restricted"             # never downgrade on resolve
        now = datetime.now(timezone.utc)
        conn.execute(
            """UPDATE tickets SET status = %(status)s, resolution_notes = %(notes)s, resolved_at = %(now)s,
                   is_reference = %(ref)s, sensitivity = %(sensitivity)s, category = %(category)s,
                   subcategory = %(subcategory)s, intent = %(intent)s, priority = %(priority)s,
                   assignment_group = %(assignment_group)s
               WHERE id = %(id)s""",
            {"status": req.status, "notes": notes, "now": now, "ref": is_reference,
             "sensitivity": sensitivity, "id": ticket_id, **labels})
        assisted = conn.execute("SELECT EXISTS (SELECT 1 FROM ticket_events WHERE ticket_id = %s "
                                "AND event = 'analysed') AS a", (ticket_id,)).fetchone()["a"]
        conn.execute("INSERT INTO ticket_events (ticket_id, event, assisted, at) VALUES (%s, 'resolved', %s, %s)",
                     (ticket_id, assisted, now))
    return {"ticket_id": ticket_id, "status": req.status, "resolved_at": now, "is_reference": is_reference,
            "assisted": assisted, "sensitivity": sensitivity, "labels": labels,
            "time_to_resolve_hours": round((now - t["created_at"]).total_seconds() / 3600, 2)}


# ----------------------------------------------------------------- feedback
def add_feedback(req: FeedbackRequest, allowed: tuple[str, ...]) -> dict:
    with connect() as conn, conn.transaction():
        found = conn.execute(
            """SELECT 1 FROM analyses a JOIN tickets t ON t.id = a.ticket_id
               WHERE a.id::text = %s AND t.sensitivity = ANY(%s)""",
            (req.analysis_id, list(allowed))).fetchone()
        if not found:
            raise NotFound(f"analysis {req.analysis_id} not found")
        row = conn.execute(
            """INSERT INTO feedback (analysis_id, target_type, target_id, verdict, comment, analyst)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
            (req.analysis_id, req.target_type, req.target_id, req.verdict, req.comment, req.analyst)).fetchone()
    return {"feedback_id": row["id"], "created_at": row["created_at"]}


# --------------------------------------------------------------------- MTTR
_MTTR_SQL = """
WITH t AS (
    SELECT t.id, t.priority, t.category, t.created_at, t.resolved_at, t.is_synthetic,
           EXISTS (SELECT 1 FROM ticket_events e WHERE e.ticket_id = t.id AND e.event = 'analysed') AS assisted
    FROM tickets t
    WHERE t.status = 'resolved' AND t.resolved_at IS NOT NULL
)
SELECT {group} AS grp, assisted, count(*) AS n,
       round((avg(extract(epoch FROM resolved_at - created_at)) / 3600)::numeric, 2) AS mean_hours,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM resolved_at - created_at))
              / 3600)::numeric, 2) AS median_hours
FROM t GROUP BY 1, 2 ORDER BY 1, 2
"""


def mttr() -> dict:
    """Mean/median time to resolve, assisted (analysed by the assistant) vs baseline.
    Baseline is the historical seed data, which is synthetic."""
    with connect() as conn:
        overall = conn.execute(_MTTR_SQL.format(group="'all'")).fetchall()
        by_priority = conn.execute(_MTTR_SQL.format(group="priority")).fetchall()
        by_category = conn.execute(_MTTR_SQL.format(group="category")).fetchall()
        to_rec = conn.execute(
            """SELECT count(*) AS n,
                      round(avg(extract(epoch FROM a.at - c.at))::numeric, 1) AS mean_seconds
               FROM ticket_events c JOIN ticket_events a ON a.ticket_id = c.ticket_id
               WHERE c.event = 'created' AND a.event = 'analysed'""").fetchone()

    def shape(rows):
        out: dict = {}
        for r in rows:
            out.setdefault(r["grp"], {})["assisted" if r["assisted"] else "baseline"] = {
                "n": r["n"], "mean_hours": float(r["mean_hours"]), "median_hours": float(r["median_hours"])}
        return out

    return {
        "note": "baseline = historical seed tickets (synthetic timestamps); "
                "assisted = tickets analysed by the assistant and then resolved",
        "overall": shape(overall)["all"] if overall else {},
        "by_priority": shape(by_priority),
        "by_category": shape(by_category),
        "time_to_recommendation": {"n": to_rec["n"],
                                   "mean_seconds": float(to_rec["mean_seconds"]) if to_rec["n"] else None},
    }


# -------------------------------------------------------------------- audit
def audit_records(allowed: tuple[str, ...], limit: int = 1000):
    """One record per analysis: input, result, decision, and every feedback entry on it."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT a.id::text AS analysis_id, a.request_id, a.ticket_id, a.role, a.created_at,
                      a.confidence_level, a.decision, a.model_versions, a.input, a.result,
                      COALESCE((SELECT jsonb_agg(jsonb_build_object(
                                  'target_type', f.target_type, 'target_id', f.target_id,
                                  'verdict', f.verdict, 'comment', f.comment, 'analyst', f.analyst,
                                  'at', f.created_at) ORDER BY f.created_at)
                                FROM feedback f WHERE f.analysis_id = a.id), '[]') AS feedback
               FROM analyses a JOIN tickets t ON t.id = a.ticket_id
               WHERE t.sensitivity = ANY(%s)
               ORDER BY a.created_at DESC LIMIT %s""",
            (list(allowed), limit)).fetchall()
    return rows
