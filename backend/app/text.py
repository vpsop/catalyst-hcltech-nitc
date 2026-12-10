"""The text that gets embedded. Ingestion and search must build it the same way,
or query vectors and stored vectors are not comparable."""


def ticket_text(title: str, description: str = "", symptoms: str | None = None) -> str:
    return "\n".join(p.strip() for p in (title, description, symptoms or "") if p and p.strip())


def chunk_text(article_title: str, section: str | None, text: str) -> str:
    return "\n".join(p.strip() for p in (article_title, section or "", text) if p and p.strip())
