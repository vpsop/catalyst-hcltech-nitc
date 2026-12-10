# Intelligent IT Ticket Analysis & Resolution Assistant

HCLTech Future Ready AI Engineer Hackathon, Use Case 1. The full brief discussion is in
[docs/project-discussion.md](docs/project-discussion.md).

## Goal

Build an assistant that takes an incoming IT ticket and does the following:
- classifies it
- finds similar or duplicate past tickets
- recommends a resolution backed by evidence, for an analyst to review
- aims to reduce MTTR measurably

It only analyses and recommends. It never closes tickets or changes systems.

**Brief requirements:**
- FR-01 classification (category / subcategory / priority / intent) with a confidence score
- FR-02 duplicate and similarity detection
- FR-03 resolution from resolved tickets or approved KB
- FR-04 evidence and traceability (source, excerpt, why it supports the answer)
- FR-05 confidence check, with a fallback to human review
- FR-06 analyst feedback
- FR-07 search and filters
- FR-08 audit trail
- FR-09 MTTR measurement

**Submission:**
- a prototype (UI or API)
- an evaluation report
- at least 3 worked examples
- a README covering setup, architecture, assumptions and trade-offs

Synthetic data is allowed, but it must be labelled as synthetic. Sensitive and restricted content must stay hidden from users who are not cleared for it.

## Architecture (target)

```
ticket -> classify (neighbour vote, LLM fallback) -> duplicates -> evidence (tickets + KB)
       -> LLM resolution draft citing evidence IDs -> confidence check -> analyst -> feedback/audit
```

## Stack

| Part | Choice |
|---|---|
| Language and packages | Python 3.12, managed with **uv**: `backend/pyproject.toml` and `uv.lock`, no requirements.txt |
| Project layout | `[tool.uv] package = false`. It is not an installed package, so always run from `backend/` with `python -m ...` |
| PyTorch | CPU-only `torch` from the pytorch-cpu index |
| Database | Postgres 16 with pgvector, run via `compose.yml` at the repo root (image `pgvector/pgvector:pg16`, user/password/db all `tickets`, port 5432) |
| Schema | `backend/sql/schema.sql` runs automatically **only on a fresh volume**. After changing the schema, run `docker compose down -v && docker compose up -d` and re-ingest |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions, normalized, loaded through langchain-huggingface. Run with `HF_HUB_OFFLINE=1` once the model is cached |
| LLM | Groq (`groq` SDK, JSON mode), model from `GROQ_MODEL`, default `openai/gpt-oss-120b` (Llama 3.3 is no longer offered on this Groq account). No other LLM is used |
| Frontend | `frontend/`: React 19 + Vite + TS, Tailwind v4, shadcn/ui (Base UI style), react-router. Talks to the API at `VITE_API_URL` (default `http://localhost:8000`). See `frontend/README.md` |

## Layout (backend/)

```
app/config.py          pydantic Settings from backend/.env (DB URL, retrieval + kNN thresholds, Groq)
app/db.py              connect() -> psycopg, dict rows, pgvector registered
app/text.py            ticket_text() / chunk_text(): the exact text that gets embedded
app/adapters/embeddings.py  get_embedder / embed_query / embed_texts
app/adapters/llm.py    chat_json(system, user) -> dict (Groq, JSON mode); LLMError
app/retrieval.py       hybrid search: find_duplicates, find_evidence, search_tickets, search_kb; list_tickets (filters only)
app/classify.py        classify(): neighbour vote, Groq fallback
app/policy.py          ticket_sensitivity(), passes_quality_gate(), ROLES (X-Role -> sensitivity levels)
app/main.py            FastAPI app: routes, CORS, X-Role caller, model warm-up at startup
app/schemas.py         request bodies (AnalyzeRequest, FeedbackRequest, ResolveRequest)
app/services.py        ticket detail, resolve (+ quality gate), feedback, MTTR, audit export
app/pipeline.py        analyze(): classify -> duplicates -> draft -> confidence -> store
app/resolution.py      draft_resolution(): Groq steps citing evidence IDs, checked; draft / needs_review / escalate
scripts/ingest.py      load the 3 CSVs in data/ into Postgres with embeddings (--reset, --no-embed)
scripts/search.py      CLI for retrieval
scripts/classify.py    CLI for classification
scripts/draft.py       CLI for the resolution draft
scripts/analyze.py     CLI for the whole pipeline (--dry-run, --json)
sql/schema.sql         tickets, kb_articles, kb_chunks, analyses, feedback, ticket_events
```

## Data (all synthetic, `is_synthetic = true`)

The project uses **only 3 CSVs in `data/` at the repo root** (`settings.seed_dir`, also set as `SEED_DIR` in `backend/.env`). The generator scripts, KB JSON sources and `clusters.json` were dropped and are not in the repo.

**`data/tickets.csv`:**
- 2,000 tickets with hand-written text.
- 8 categories, 62 category/subcategory pairs, 21 assignment groups. Intent is one of Incident, Service Request, Question or Change Request; priority is P1–P4.

**`data/kb_articles.csv` + `data/kb_chunks.csv`:**
- 50 hand-written KB articles, KB-001 to KB-050.
- 2 of them are drafts (`approved = false`).
- Sensitivity: 3 restricted, 26 internal, 21 public.
- 237 chunks, one per section (sections under 80 characters were merged into the previous chunk).

**How ingest derives fields:**
- **Every ticket is standalone.** There is no parent or cluster.
- `is_reference` (a usable resolved example) is true when:
  - status is resolved,
  - the notes have at least 25 characters and at least 4 words,
  - and the notes don't start with "duplicate".
- `sensitivity` is restricted for:
  - Security: Suspicious Sign-in, Malware, Lost or Stolen Device and Vulnerability;
  - Access & Identity: Privileged Access.

  Everything else is internal.

**What ingest produced:** 2,000 tickets, of which 1,553 are reference and 88 restricted, all embedded. 50 articles. 237 chunks, all embedded.

The `related_clusters` column in `kb_articles` is carried over from the CSV and is **not used**: don't build on it, and don't do retrieval evaluation unless asked.

## What's done

1. Synthetic tickets and KB, schema, and an idempotent ingest. Upsert keeps a stored embedding when its text is unchanged; stale chunks are deleted.
2. **Hybrid retrieval** (`app/retrieval.py`):
   - Combines pgvector cosine search (HNSW, `iterative_scan = relaxed_order`) with Postgres full-text search (an OR of the query's lexemes), fused by RRF with k=60.
   - Sensitivity is always filtered in SQL. Every call takes `allowed_sensitivity`.
   - `find_duplicates` searches tickets in any status.
   - `find_evidence` returns reference tickets plus chunks of approved KB articles (at most 2 chunks per article).
   - `possible_duplicate` is set when semantic similarity ≥ 0.80. This threshold has not been tuned.
3. **Classification** (`app/classify.py`):
   - Looks at the top 10 resolved or closed hits. A hit counts as a neighbour when its semantic similarity is ≥ 0.50.
   - With at least 3 neighbours and a category vote share of at least 60%, a similarity-weighted vote decides:
     - subcategory and assignment group are voted within the winning category;
     - each label's confidence is its vote share.
   - Otherwise Groq classifies the ticket against the taxonomy, which is read from the database. An invalid answer gets one retry.
   - If Groq fails, the weak vote is returned with `needs_review = True`. With no neighbours at all, the labels are empty and `source = "none"`.
   - A quick check on 300 tickets: about 13% have no neighbours at 0.50; with 3 or more neighbours the category vote is right about 84% of the time.
   - Tested against the real Groq API (2026-12-10): the fallback returns valid taxonomy labels in about 10 s. LLM-sourced labels carry **no confidence score**, and vague tickets get a confident-looking guess instead of being flagged. The confidence step must handle both.

4. **Resolution draft** (`app/resolution.py`):
   - Uses `find_evidence` (5 tickets + 5 KB chunks). Only hits with semantic similarity ≥ 0.45 go to Groq, labelled with real IDs (`T-10144`, `KB-016#5`).
   - One Groq JSON call returns `summary`, `steps` (each with `citations`), `evidence_sufficient` and `questions` for the user.
   - Each step is checked. Cited IDs that weren't supplied are removed, and a step with no valid citation is dropped. A step is also dropped when fewer than 30% of its content words appear in the evidence it cites.
   - **escalate** when there is no usable evidence, when the best *cited* evidence is below 0.60 similarity, when the model says the evidence doesn't cover the problem, or when no step survives. Surviving steps are kept as leads only. **needs_review** when steps were dropped, or when the draft is extractive (LLM failed or disabled: top 2 past resolutions quoted). Otherwise **draft**.
   - Restricted evidence is filtered in SQL before the LLM sees it. Checked: without clearance, the stolen-laptop tickets are never shown and the ticket escalates.
   - Thresholds are in `config.py` and have not been tuned. Groq takes about 10 s per draft.

5. **Pipeline** (`app/pipeline.py`, `analyze(ticket, allowed_sensitivity)`):
   - Runs classify → `find_duplicates` (any status, top 5) → `draft_resolution`, timing each step. Returns one plain-JSON result dict.
   - **Overall confidence:** LOW if the draft escalates or classification found nothing. HIGH if the draft is a plain draft, the labels came from the neighbour vote without `needs_review`, and category agreement is ≥ 70%. Otherwise MEDIUM. The decision is recommend, recommend_with_caution or escalate.
   - **LOW escalation:** goes to the predicted assignment group only when the vote chose it, otherwise to "Service Desk". Clarifying questions are included unless the level is HIGH.
   - A possible duplicate of an **open** ticket adds `duplicate_of` and a reason ("consider linking"). It doesn't change the level.
   - `persist=True` stores everything in one transaction. The new ticket goes into `tickets` as `open`, with the next `T-` id, the predicted labels, sensitivity from `app/policy.py` and its embedding, so later tickets find it as a duplicate. Also stored: an `analyses` row with input, result, level, decision and model versions, plus `created` and `analysed` events (assisted).
   - Checked: account lockout → HIGH. Vague ticket → LOW, sent to Service Desk. A second report of a stored SAP outage → flagged as a duplicate of the open ticket. Stolen laptop → stored as `restricted`.
   - Known weaknesses:
     - Priority is a neighbour vote, so an office-wide outage came out P3.
     - Classification only uses neighbours the caller may see, so an uncleared analyst could label a sensitive ticket as `internal`.
     - Input is not redacted for PII yet.
     - The first call takes about 6 s extra to load the embedding model.

6. **API** (`app/main.py`; run with `uv run uvicorn app.main:app --reload`):
   - **Roles:** the `X-Role` header is `analyst` (public + internal, the default) or `security` (adds restricted). Any other value gets 400. There is no login.
   - **Hidden tickets:** a ticket the caller may not see returns 404 everywhere, so its existence isn't revealed.
   - `GET /health`, `GET /taxonomy` (categories, subcategories, groups, intents, priorities, roles).
   - `POST /analyze` (`?dry_run=true` stores nothing) returns the pipeline result dict.
   - `POST /feedback` takes `analysis_id`, `target_type` (similar_ticket / recommendation / classification), `target_id` and `verdict` (useful / incorrect / unresolved). 404 if the analysis isn't visible.
   - `GET /tickets/search`: with `q` it runs a hybrid search; without `q` it lists tickets newest first. Filters: category, subcategory, status (repeatable), service, environment, assignment_group, created_from, created_to, limit.
   - `GET /tickets/{id}` returns the ticket, its events, its analyses and the latest analysis result.
   - `POST /tickets/{id}/resolve` takes `status` (resolved / closed), `resolution_notes` and optional corrected labels, checked against the taxonomy. It:
     - sets `is_reference` through the quality gate, so a resolved ticket becomes evidence straight away;
     - never downgrades a restricted ticket;
     - logs a `resolved` event, with `assisted` true if the ticket was analysed;
     - returns 409 if the ticket is already resolved or closed.
   - `GET /metrics/mttr` gives the mean and median hours to resolve, baseline (seed data, synthetic) vs assisted, overall and by priority and category, plus the average seconds from created to analysed.
   - `GET /audit/export` is JSON Lines: one analysis per line with input, result, decision, model versions and its feedback.
   - Endpoints are sync `def`, so the blocking pipeline runs in the thread pool. A DB outage returns 503. CORS allows any origin (`cors_origins = ["*"]`, no credentials are used), because Vite moves to 5174+ when 5173 is taken.
   - LOW escalation without a voted group goes to "Service Desk L1", a real group in the data.
   - Port 8000 may be taken by the older project in `~/Documents/catalyst-hcltech-nitc`. Use `--port 8001` if so.

## Next steps (agreed order)

1. ~~Hook up the frontend (React + Vite) to the API.~~ Done on branch `feature/frontend`: pages Analyze, Tickets, Ticket detail (resolve), MTTR, Audit.

Next: MTTR measurement, worked examples, the evaluation report and the README.

## Commands (from backend/)

```bash
docker compose up -d                       # from the repo root
uv sync
uv run python -m scripts.ingest            # --reset to truncate first
uv run python -m scripts.search "account locked after password change" [--mode evidence]
uv run python -m scripts.classify "printer jams" --description "..." [--no-llm]
uv run uvicorn app.main:app --reload [--port 8001]   # API, docs at /docs
uv run python -m scripts.analyze "sap fiori 503" --description "..." [--service ...] [--dry-run] [--json]
uv run python -m scripts.draft "vpn certificate error" --description "..." [--sensitivity ...] [--no-llm]
```

Frontend (from `frontend/`): `npm install`, `npm run dev` (port 5173), `npm run build`.

## Working rules from the user

- Keep the backend minimal: only code for the current phase. The user removed everything unrelated.
- Use the flat `backend/app` layout, not `src/<pkg>`.
- Never commit `backend/.env`, because it holds API keys. Commit only when asked.
- Don't generate ticket or KB text with an external LLM. The seed text was written by hand.
