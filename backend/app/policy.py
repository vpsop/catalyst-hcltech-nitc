"""Data rules shared by ingestion, the pipeline and the API."""

# Role (X-Role header) -> sensitivity levels it may see. Not authentication: the
# prototype trusts the header, as agreed for the hackathon.
ROLES = {
    "analyst": ("public", "internal"),
    "security": ("public", "internal", "restricted"),
}
DEFAULT_ROLE = "analyst"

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


def passes_quality_gate(status: str, resolution_notes: str | None) -> bool:
    notes = (resolution_notes or "").strip()
    return (
        status == "resolved"
        and len(notes) >= MIN_NOTE_CHARS
        and len(notes.split()) >= MIN_NOTE_WORDS
        and not notes.lower().startswith("duplicate")
    )


def ticket_sensitivity(category: str | None, subcategory: str | None) -> str:
    return "restricted" if (category, subcategory) in SENSITIVE_SUBCATEGORIES else "internal"
