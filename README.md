# IT Ticket Analysis & Resolution Assistant

An assistant for IT service-desk analysts. It reads an incoming ticket and then:

- **classifies** it (category, subcategory, intent, priority, assignment group) with a confidence score;
- **finds similar and duplicate tickets**, including open ones, so a new report of an ongoing outage is linked to it;
- **drafts resolution steps** from resolved past tickets and approved knowledge-base articles, with every step citing its source;
- **judges how much to trust the result**: it recommends, recommends with caution, or escalates with questions for the user.

The analyst stays in charge. The assistant only analyses and recommends: it never closes tickets, runs fixes or writes to a live ticketing system. Feedback, resolutions and timestamps are recorded, so every recommendation can be audited and its effect on MTTR (mean time to resolve) can be measured.

Built for the HCLTech Future Ready AI Engineer Hackathon, Use Case 1 (Intelligent IT Ticket Analysis & Resolution).

## Contents

- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Data](#data)
- [Running it](#running-it)
- [Using it](#using-it)
- [API](#api)
- [Project layout](#project-layout)
- [Assumptions and trade-offs](#assumptions-and-trade-offs)
- [Known limitations](#known-limitations)

## How it works

```
new ticket
  ├─ 1. classify ─────── vote of similar resolved tickets ── too few or they disagree? ──► LLM (Groq)
  ├─ 2. duplicates ───── hybrid search over all tickets, any status
  ├─ 3. evidence ─────── hybrid search over resolved tickets + approved KB sections
  ├─ 4. draft ────────── LLM writes steps citing evidence IDs ──► each step checked, unsupported ones dropped
  └─ 5. confidence ───── HIGH: recommend · MEDIUM: recommend with caution · LOW: escalate
                                         │
  stored: ticket (open), analysis, events ┘   later: feedback, resolve ──► becomes evidence for future tickets
```

**1. Classification.** The assistant looks at the 10 most similar resolved or closed tickets. When at least 3 of them are close enough (cosine similarity ≥ 0.50) and at least 60% agree on the category, a similarity-weighted vote decides every label, and each label's confidence is its vote share. Otherwise the LLM classifies the ticket. It can only pick labels from the taxonomy, which is read from the database, and an invalid answer is retried once. On a 300-ticket spot check, the vote picked the right category about 84% of the time when it had 3 or more neighbours.

**2–3. Retrieval.** Each search runs two rankings and merges them with reciprocal rank fusion:

- **Semantic:** pgvector cosine similarity on `all-MiniLM-L6-v2` embeddings. It catches paraphrases ("can't log in" vs "authentication failure").
- **Keyword:** Postgres full-text search. It catches exact error codes, hostnames and product names.

Every query filters on the caller's allowed sensitivity levels in SQL, so restricted tickets never leave the database for a caller who may not see them.

**4. Resolution draft.** Only evidence with similarity ≥ 0.45 is sent to the LLM, labelled with its real ID (`T-11377`, `KB-016#5`). The LLM must cite IDs on every step and may say the evidence does not cover the problem. Each step is then checked:

- citations to IDs that weren't supplied are removed;
- a step left with no citation is dropped;
- a step is dropped when fewer than 30% of its content words appear in the evidence it cites.

If the LLM is unavailable, the assistant quotes the two best past resolutions instead.

**5. Confidence and decision.**

| Level | When | Decision |
|---|---|---|
| HIGH | Every step is cited and supported, the best cited evidence has similarity ≥ 0.60, and the labels came from a vote with ≥ 70% agreement | recommend |
| MEDIUM | Anything in between, e.g. labels chosen by the LLM, or some steps dropped | recommend with caution |
| LOW | No usable evidence, the best cited evidence is below 0.60, the LLM says the evidence doesn't fit, no step survived, or nothing to classify from | escalate with clarifying questions, to the voted team or to Service Desk L1 |

A likely duplicate of an **open** ticket is reported separately ("consider linking T-…").

**Learning loop.** A new ticket is stored as `open` with its embedding, so the next report of the same problem finds it. When an analyst resolves it, the resolution notes go through a quality gate: the ticket must be resolved (not just closed), and the notes must have at least 25 characters and 4 words and must not start with "duplicate". A ticket that passes becomes evidence for future tickets straight away.

## Architecture

```
┌──────────────────────────────┐   REST + X-Role header   ┌──────────────────────────────────────┐
│ frontend/  React 19 + Vite   │ ───────────────────────► │ backend/  FastAPI                    │
│ Analyze · Tickets · Ticket   │                          │  app/main.py      routes, roles      │
│ detail · Metrics · Audit     │ ◄─────────────────────── │  app/pipeline.py  analyze()          │
└──────────────────────────────┘                          │  app/classify.py  vote + LLM         │
                                                          │  app/retrieval.py hybrid search      │
                                                          │  app/resolution.py cited draft       │
                                                          │  app/services.py  resolve, feedback, │
                                                          │                   MTTR, audit        │
                                                          └───────┬──────────────────┬───────────┘
                                                                  │                  │
                                         ┌────────────────────────▼──────┐   ┌───────▼──────────────┐
                                         │ Postgres 16 + pgvector        │   │ Groq API             │
                                         │ tickets, kb_articles,         │   │ openai/gpt-oss-120b  │
                                         │ kb_chunks, analyses, feedback,│   │ JSON mode            │
                                         │ ticket_events                 │   └──────────────────────┘
                                         │ HNSW + full-text indexes      │
                                         └───────────────────────────────┘
          Embeddings: sentence-transformers/all-MiniLM-L6-v2, run locally on CPU (384 dimensions)
```

| Part | Choice | Why |
|---|---|---|
| Backend | FastAPI, Python 3.12, managed with uv | Small, typed, easy to run |
| Database | Postgres 16 + pgvector, one container | Vectors, full-text search, ticket data and audit log in one place. Access control is a normal `WHERE` clause |
| Embeddings | `all-MiniLM-L6-v2`, local CPU | Free, fast, and ticket text never leaves the machine for embedding |
| LLM | Groq, `openai/gpt-oss-120b`, JSON mode | Free tier, fast. Used only where judgement is needed: classifying unclear tickets and writing the draft |
| Frontend | React 19, Vite, TypeScript, Tailwind v4, shadcn/ui | Quick to build a clean analyst UI |

## Data

All data is **synthetic** and flagged `is_synthetic = true` in the database. The ticket and KB text was written by hand, not generated by an LLM. Three CSV files in [`data/`](data/) are loaded by the ingest script:

| File | Contents |
|---|---|
| `tickets.csv` | 2,000 tickets, Jan 2025 – Dec 2026. 8 categories, 62 subcategories, 21 assignment groups. 1,566 resolved, 385 closed, 49 open or in progress |
| `kb_articles.csv` | 50 KB articles (KB-001 to KB-050). 48 are approved; 2 are drafts and are never used as evidence |
| `kb_chunks.csv` | 237 sections of those articles; each one is a unit of evidence |

Fields derived at load time:

- **`is_reference`:** passes the quality gate above. 1,553 tickets are usable as evidence.
- **`sensitivity`:** these subcategories are `restricted`: suspicious sign-in, malware, lost or stolen devices, vulnerabilities and privileged access. That covers 88 tickets. Everything else is `internal`. KB articles carry their own sensitivity.

## Running it

### Prerequisites

- Docker with Compose
- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node.js 20.19+ or 22+, and npm (Vite 8)
- A free Groq API key from https://console.groq.com/keys

### 1. Start Postgres

From the repo root:

```bash
docker compose up -d
```

This starts `pgvector/pgvector:pg16` on port 5432 (user, password and database are all `tickets`) and creates the schema from [`backend/sql/schema.sql`](backend/sql/schema.sql) on first start.

> The schema only runs on a fresh volume. After changing it, run `docker compose down -v && docker compose up -d` and load the data again.

### 2. Configure and install the backend

```bash
cd backend
cp .env.example .env      # then put your GROQ_API_KEY in .env
uv sync                   # installs dependencies, incl. CPU-only PyTorch
```

### 3. Load the data

```bash
uv run python -m scripts.ingest
```

This embeds all tickets and KB sections; the first run also downloads the embedding model (~90 MB). It takes about a minute and should end with:

```
tickets      2000 (1553 reference, 88 restricted, 2000 embedded)
kb_articles  50 (48 approved)
kb_chunks    237 (237 embedded)
```

Ingest can be re-run safely, because rows are updated in place. Use `--reset` to empty the tables first, which also deletes analyses, feedback and events.

### 4. Start the API

```bash
uv run uvicorn app.main:app --reload
```

The API is at http://localhost:8000, with interactive docs at http://localhost:8000/docs. Check it with:

```bash
curl localhost:8000/health
# {"status":"ok","database":"ok","llm_configured":true}
```

Once the model is cached, set `HF_HUB_OFFLINE=1` to skip the Hugging Face check at startup.

### 5. Start the frontend

In a second terminal:

```bash
cd frontend
npm install
cp .env.example .env.local   # only needed if the API is not on localhost:8000
npm run dev
```

Open http://localhost:5173.

> **Port 8000 already in use?** Start the API with `--port 8001` and set `VITE_API_URL=http://localhost:8001` in `frontend/.env.local`.

## Using it

**In the browser:**

| Page | What to do |
|---|---|
| **Analyze** (`/`) | Enter a ticket. You get the confidence level and decision, the drafted steps with their citations, the evidence behind them, the predicted labels and similar tickets. Every part has *Useful / Incorrect / Did not resolve* feedback buttons. Tick "dry run" to analyse without storing anything |
| **Tickets** | Search by text, or filter by category, status, service, environment, team and date |
| **Ticket detail** | Fields, event timeline, past analyses, and a form to resolve the ticket and correct its labels |
| **Metrics** | Time to resolve, assisted vs baseline, overall, by priority and by category |
| **Audit** | Every analysis with its decision and feedback; download as JSON Lines |

The role picker in the header switches between **analyst** (sees public and internal tickets) and **security** (also sees restricted ones).

**Tickets to try:**

| Ticket | What you should see |
|---|---|
| *Account locked after password change*, "I changed my password yesterday and now my account keeps locking every hour" | HIGH: find the lockout source (event 4740), update the old password on phones, unlock |
| *VPN certificate error*, "GlobalProtect says the gateway server certificate is invalid" | HIGH: steps from the expired-certificate incident and the VPN KB article |
| *Something is wrong*, "It stopped working this morning" | LOW: escalated to Service Desk L1 with questions for the user |
| *Laptop stolen from my car*, as **analyst** and then as **security** | The analyst never sees the restricted stolen-laptop tickets; security gets a draft that cites them |
| Submit an outage ticket, then a second report of the same outage | The second one is flagged as a possible duplicate of the first, still-open ticket |

**From the command line** (in `backend/`, handy for debugging one stage):

```bash
uv run python -m scripts.search   "account locked after password change" [--mode evidence]
uv run python -m scripts.classify "printer jams" --description "..." [--no-llm]
uv run python -m scripts.draft    "vpn certificate error" --description "..." [--sensitivity public internal restricted]
uv run python -m scripts.analyze  "sap fiori 503" --description "..." [--dry-run] [--json]
```

## API

Every endpoint accepts an `X-Role` header, `analyst` (the default) or `security`. A ticket the caller may not see returns 404, so its existence isn't revealed.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Database and LLM status |
| GET | `/taxonomy` | Valid categories, subcategories, teams, intents, priorities and roles |
| POST | `/analyze` | Run the full pipeline on a ticket (`?dry_run=true` stores nothing) |
| POST | `/feedback` | Rate a similar ticket, a step or a label: useful / incorrect / unresolved |
| GET | `/tickets/search` | Hybrid search with `q`, or a filtered list without it |
| GET | `/tickets/{id}` | Ticket, events, analyses and the latest result |
| POST | `/tickets/{id}/resolve` | Resolve or close, optionally correcting labels. Applies the quality gate |
| GET | `/metrics/mttr` | Time to resolve, assisted vs baseline |
| GET | `/audit/export` | One analysis per line (JSON Lines): input, result, decision, feedback |

The full request and response schemas are at `/docs`.

## Project layout

```
compose.yml                 Postgres + pgvector
data/                       the 3 synthetic CSVs
backend/
  app/
    main.py                 FastAPI app and routes
    pipeline.py             analyze(): classify → duplicates → draft → confidence → store
    classify.py             neighbour vote with LLM fallback
    retrieval.py            hybrid search (pgvector + full-text, RRF), sensitivity filtering
    resolution.py           LLM draft with citation and support checks
    services.py             ticket detail, resolve, feedback, MTTR, audit
    policy.py               sensitivity rule, quality gate, roles
    schemas.py              request bodies
    config.py               settings and thresholds (from backend/.env)
    db.py, text.py          connection; the exact text that gets embedded
    adapters/               embeddings (local model), llm (Groq)
  scripts/                  ingest and command-line tools for each stage
  sql/schema.sql            tables and indexes
frontend/
  src/pages/                Analyze, Tickets, Ticket detail, Metrics, Audit
  src/components/           analysis view, feedback, layout, shadcn/ui
  src/lib/                  API client, response types, role context
docs/project-discussion.md  design discussion: brief, architecture and plan
```

## Assumptions and trade-offs

- **Retrieval decides; the LLM writes.** Labels come from a vote of similar tickets whenever the vote is clear, and the LLM is used only for unclear tickets. That is cheaper, repeatable, and gives a confidence score that means something. The LLM sees only retrieved evidence, and its steps are checked afterwards.
- **One database, not a separate vector store.** pgvector keeps vectors, keyword search, filters, access control and the audit trail in Postgres, with one container to run.
- **Hybrid search over semantic search alone.** Tickets mix loose wording with exact identifiers; keyword search catches the identifiers.
- **Rule-based confidence.** Fixed thresholds on vote share, evidence similarity and checked steps are easy to explain to an analyst and to a judge. The values are reasonable starting points and **have not been tuned** on a labelled set. All of them are in [`backend/app/config.py`](backend/app/config.py).
- **Word-overlap support check.** Dropping steps whose words aren't in the cited evidence is crude, but it is transparent and catches steps the LLM made up. A real deployment would use an entailment model.
- **Roles via a header, not login.** `X-Role` stands in for authentication, which was out of scope for the prototype. The sensitivity filtering behind it is real and is enforced in SQL.
- **The baseline MTTR is synthetic.** The baseline comes from the seed tickets' generated timestamps. The assisted figure comes from tickets analysed and resolved in the app, i.e. demo sessions. The two show how MTTR would be measured, not a real production result.

## Known limitations

- **Priority** is voted from similar tickets, so it doesn't reflect impact: an outage for a whole office can come out as P3.
- **Classifying sensitive tickets:** classification only uses tickets the caller can see, so an analyst without clearance may label a sensitive ticket as `internal`.
- **Personal data** in ticket text is stored as typed; it isn't redacted.
- **Latency:** each analysis makes one or two Groq calls (about 2–10 s), and the API loads the embedding model at startup (a few seconds).
- **No formal evaluation yet.** The numbers above come from spot checks, not a held-out test set.
