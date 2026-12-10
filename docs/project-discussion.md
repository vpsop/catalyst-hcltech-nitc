# Project Discussion: Intelligent IT Ticket Analysis & Resolution Assistant

Exported chat log, 2026-12-10. HCLTech Future Ready AI Engineer Hackathon, Use Case 1.

---

## 1. User: "Project Description, Plan and Architecture"

**Assistant:** I'd like to write this, but the repo has nothing to work from yet. It only has a `.gitignore` (set up for Python) and a README that says "hello / hello again". There's no code or problem statement to describe, plan or design around. The name suggests an HCLTech Catalyst project at NIT Calicut, but I don't want to make up what it's about.

To write a real Project Description, Plan and Architecture, I need:

1. **The problem statement:** what you're building and for whom. If you have the hackathon or assignment brief, paste it in.
2. **Constraints:** the deadline, team size, any required tech or platform, and how it will be judged.
3. **Tech preferences, if any:** the `.gitignore` points to Python. Is there a framework, database, frontend or ML stack you plan to use?
4. **Where it should go:** filling in `README.md` in the repo, a separate `docs/` file, or a shareable doc for your team or judges.

---

## 2. User shared the brief: *ITTicketAnalysis&Resolution_AIEngineer_Usecase1.pdf*

**Summary of the brief:**

- **Problem:** Enterprise IT support gets large volumes of tickets (access issues, application failures, configuration problems, recurring incidents). Manual classification, duplicate detection and resolution lookup increase handling time and drive up MTTR. Build an assistant that analyses incoming tickets, finds similar historical cases and recommends an evidence-backed resolution for an analyst to review, with the goal of measurably reducing MTTR.
- **Functional requirements:**
  - FR-01 Ticket classification (category, subcategory, priority or intent from a defined taxonomy) with a confidence score
  - FR-02 Duplicate and similarity detection (title, description, symptoms, affected service, metadata)
  - FR-03 Resolution recommendation from resolved historical cases or approved knowledge
  - FR-04 Evidence and traceability (source, excerpt, reason it supports the recommendation)
  - FR-05 Confidence and fallback (flag low confidence, avoid unsupported conclusions, human-review or escalation path)
  - FR-06 Analyst feedback (useful / incorrect / unresolved)
  - FR-07 Search and filtering (application, category, date, status, assignment group, environment)
  - FR-08 Audit-friendly output (input, classification, evidence, recommendation, reviewer decision)
  - FR-09 MTTR measurement (creation, recommendation and resolution timestamps; assisted vs manual baseline)
- **Submission:** working prototype (UI or API), evaluation report, at least 3 evidence-backed worked examples, README (setup, architecture, assumptions, trade-offs).
- **Evaluation:** classification quality, duplicate retrieval quality, resolution usefulness, confidence and fallback, traceability.
- **Scope:** analyse and recommend only (no automatic closure, privileged remediation or production ITSM changes). Rules, ML, semantic retrieval or GenAI are all allowed if the result is explainable and evidence-backed. Synthetic or de-identified data is allowed if generated labels and assumptions are identified. Sensitive content and access restrictions must be respected.

**Assistant:** Wrote a full Project Description, Plan and Architecture into `README.md`. *(The user then asked for this to be reverted; see the next turn.)*

---

## 3. User: "revert readme change. I just want to talk about the architecture and all of this project"

**Assistant:** I've reverted the README, so it's back to the original "hello / hello again" and the working tree is clean.

### What the judges actually care about

It's tempting to read this as "build a chatbot for tickets." But the brief's evaluation section rewards four things:

1. **Measurable quality:** classification accuracy, and whether real duplicates rank near the top.
2. **Traceability:** every claim points back to a source ticket or knowledge article.
3. **Honest uncertainty:** weak evidence leads to escalation, not a confident guess.
4. **An MTTR number:** time-to-resolve with the assistant versus without it.

So the core of the project is **finding the right past tickets and judging how much to trust them**. The LLM is a thin layer on top that writes up the answer.

### The architecture in one line

**Ticket → clean up → classify → find similar tickets → re-score → write recommendation from evidence → confidence check → analyst**

Logging and feedback run alongside the whole flow.

The parts where design decisions matter:

- **Finding similar tickets.** IT tickets mix exact identifiers (error codes, hostnames, app names) with loose wording ("can't log in" vs "auth failure"). Keyword search catches the first, meaning-based search catches the second. A second model that re-scores the top ~50 matches is what tells real duplicates apart from keyword lookalikes, which the brief calls out explicitly.
- **Classification.** Use a classic classifier (embeddings with logistic regression) rather than asking the LLM. It's cheaper, more consistent, and gives confidence scores you can calibrate. The categories of the nearest past tickets serve as a second opinion.
- **Recommendation.** The LLM sees only the retrieved evidence and must cite evidence IDs. A check after generation drops anything it can't back up.
- **Confidence.** Several signals feed one decision: how sure the classifier is, how strong the best match is, whether the top matches agree, and how many cited steps survived the check. That decision is High (show), Medium (show with a warning) or Low (ask a clarifying question or escalate).

### The parts most likely to go wrong

- **Data.** Everything depends on whether you have seed tickets with resolution notes and timestamps. Synthetic data must be clearly labelled.
- **MTTR.** You can't measure real MTTR at a hackathon. Compare historical created→resolved times (manual handling) with timed sessions on held-out tickets using the assistant, and state that clearly.
- **Evaluating duplicate search.** You need a small hand-labelled set of duplicate pairs. Without it you can't report any retrieval quality numbers.

### Questions to settle

- How long is the hackathon, and how many people are on the team?
- Has HCLTech provided ticket data, or are you creating it?
- Are you limited to a particular LLM provider or cloud?
- Do the judges want a polished UI, or is a working API with a simple screen enough?

---

## 4. User: "So at start we start with a knowledgebase and empty ticket history right? and as tickets get resolved they go in history as reference for future tickets, am i right? And we need two vector databases/tables one for knowledgebase and one for tickets history. right?"

**Assistant:** You're partly right.

### 1. You don't start with an empty ticket history

The feedback loop is correct: resolved tickets become references for future tickets. But you can't start with zero history:

- **Duplicate detection (FR-02)** would have nothing to search against.
- **The classifier (FR-01)** needs labelled past tickets to learn from.
- **The evaluation** needs labelled tickets and an MTTR baseline from manual handling.

Day one:

- **Knowledge base:** approved how-to articles and runbooks.
- **Seeded ticket history:** sample or synthetic tickets (labelled as synthetic), with resolution notes and timestamps.

**Don't add every resolved ticket to the reference pool automatically.** Resolution notes are often useless ("fixed", "closed, no response from user", "duplicate"). Quality gate:

- The status is genuinely resolved, not just closed.
- The resolution notes are long enough to be useful, or contain actual steps.
- An analyst didn't mark the recommendation as *incorrect*. Tickets marked *useful* get a small trust boost.

### 2. Two vector stores: right idea, with refinements

Use **one vector database with two collections** (or one table with a `source_type` field):

| | Ticket history | Knowledge base |
|---|---|---|
| Unit stored | One ticket (title + description + symptoms) | Article **chunks** |
| Used for | Duplicate detection **and** resolutions | Resolutions only |
| Trust | Varies (depends on note quality) | High (approved content) |
| Metadata | Service, environment, assignment group, status, timestamps | Article ID, section, version, approval status |
| Changes | Grows constantly | Changes rarely, versioned |

- **Include open tickets in duplicate search** (e.g. an outage producing 40 tickets in an hour). Duplicate search covers all statuses; recommendations use only resolved tickets.
- **Keep keyword indexes as well** for both collections, for exact error codes and hostnames.

```
New ticket
   ├─► Ticket collection (all statuses) ──► duplicates / similar cases
   ├─► Ticket collection (resolved only) ─┐
   └─► KB collection (approved chunks) ───┴─► evidence ─► recommendation

On resolution ─► quality gate ─► add/update in ticket collection
```

Optional extra: if the same fix keeps resolving tickets, flag it as a **candidate KB article** for human approval.

---

## 5. User: "okay come up with the architecture for the project and how to start the work"

**Assistant:**

### Architecture

```
                 ┌──────────────────────────────┐
                 │   Analyst UI                 │
                 └──────────────┬───────────────┘
                                │ REST
┌───────────────────────────────▼────────────────────────────────┐
│                     FastAPI backend                            │
│                                                                │
│  /analyze ─► Preprocess ─► Classify ─┐                         │
│              (normalise,             │                         │
│               redact PII)            ▼                         │
│                         Retrieve (hybrid) ─► Re-rank ─┐        │
│                         · tickets: all statuses       │        │
│                           → duplicates                │        │
│                         · tickets: resolved + KB      ▼        │
│                           → evidence        Recommend (LLM,    │
│                                             cite evidence IDs, │
│                                             validate)          │
│                                                   │            │
│                                      Confidence gate           │
│                              High / Medium / Low → escalate    │
│                                                                │
│  /feedback   /events   /search   /metrics/mttr   /audit/export │
│                                                                │
│  On resolve ─► quality gate ─► embed ─► add to ticket history  │
└───────────────────────────────┬────────────────────────────────┘
                                │
                 ┌──────────────▼───────────────┐
                 │  Postgres + pgvector         │
                 │  structured · vector ·       │
                 │  full-text · audit           │
                 └──────────────────────────────┘
```

**Storage choice: Postgres with pgvector** rather than a separate vector database:

- Ticket data, vectors, keyword search (built-in full-text search) and the audit log live in **one database**.
- **Filters and access control are a normal `WHERE` clause** applied during the search (FR-07 and the sensitive-data rule).
- One service to run in Docker.

### Data model

| Table | Key fields |
|-------|-----------|
| `tickets` | id, title, description, symptoms, service, environment, assignment_group, category, subcategory, priority, status, sensitivity, created_at, resolved_at, resolution_notes, is_synthetic, is_reference, embedding, tsv |
| `kb_articles` | id, title, version, approved, owner |
| `kb_chunks` | id, article_id, section, text, embedding, tsv |
| `analyses` | id, ticket_id, predictions + probabilities, confidence_level, decision, model_versions, created_at |
| `evidence` | analysis_id, source_type, source_id, excerpt, score, match_reasons, rank |
| `recommendations` | analysis_id, steps, evidence_ids |
| `feedback` | analysis_id, target, verdict, comment, analyst, at |
| `ticket_events` | ticket_id, event, at |

### Components

| Component | Approach |
|-----------|----------|
| Embeddings | Local sentence-transformers model |
| Retrieval | pgvector + Postgres full-text, merged with reciprocal rank fusion |
| Re-ranking | Cross-encoder over the top ~50 |
| Classifier | Logistic regression on embeddings, calibrated; neighbour vote as second signal |
| Recommender | LLM with strict JSON output citing evidence IDs; validator drops uncited steps; extractive fallback |
| Confidence | Rule-based combination of classifier probability, best re-rank score, neighbour agreement, citations kept |

### How to start

**Get one ticket all the way through the system first, with every part as dumb as possible, then improve each part.**

1. **Skeleton:** repo layout, Docker Compose with Postgres + pgvector, FastAPI `/health`, database schema.
2. **Data:** seed tickets (with deliberate duplicate clusters and near-miss decoys, flagged synthetic), KB articles, frozen train/validation/test split, labelled duplicate pairs.
3. **Thin vertical slice:** ingestion, `/analyze` with vector search only, bare UI.
4. **Improve each part in parallel** (retrieval, classifier, LLM + confidence, UI + MTTR).
5. **Evaluate and package:** report, three worked examples, README, demo script.

---

## 6. User: "The tech stack will be fastapi frontend will be reactJS. Its a 6 hour hackathon. keep the structure same need Postgres + pgvector, LLM provider can be any free provider with tools and structured output support. They asked us to choose our own dataset"

**Assistant:** Six hours means building the smallest version of each part that works and cutting anything that doesn't produce a number or a demo moment.

### Final stack

| Layer | Choice |
|------|--------|
| Backend | FastAPI |
| Frontend | React (Vite) |
| Database | Postgres + pgvector, in Docker |
| Keyword search | Postgres built-in full-text search |
| Embeddings | Local sentence-transformers (`all-MiniLM-L6-v2`, 384 dimensions) |
| Classifier | scikit-learn logistic regression on embeddings, calibrated |
| LLM | **Groq** (Llama 3.3 70B, free tier, tools + JSON output) or **Gemini Flash** (free tier, JSON-schema output); keep the other as backup |

All LLM calls go through one function so switching providers is a one-line change.

**Use tools sparingly.** Run retrieval in code, then make **one structured-output call** with the evidence. Optional tool use: when confidence is low, the LLM calls an `ask_clarification` or `escalate` tool.

### Dataset

Pick one that **already has resolutions**.

**Recommendation:** Hugging Face `Tobi-Bueck/customer-support-tickets` (synthetic; subject, body, answer, type, queue, priority, language, tags). Check licence and fields first.

- English only; sample ~1,500–3,000 tickets.
- Map: queue → category, type → intent, priority → priority.
- **Add generated timestamps** (varying by priority) and an `environment` field, flagged as generated.
- **KB:** ~15 LLM-written articles, one per main category, marked approved.
- **Duplicate test set:** ~40 test tickets with LLM-written paraphrases as labelled duplicate pairs.

Fallback: Kaggle "IT Service Ticket Classification" (real IT text, but **no resolutions**).

### Keep / simplify / cut

| Keep (core) | Simplify | Cut / stretch goal |
|---|---|---|
| Classification with confidence | Access control: `sensitivity` column + `role` per request | Login / authentication |
| Hybrid search with filters | Confidence: 3 signals, set thresholds | Re-ranker (only if ahead) |
| LLM recommendation with checked citations | Assisted MTTR from timed demo sessions, labelled | KB article suggestions |
| Confidence gate + escalation | Audit log as one JSON column per analysis | Docker for the app |
| Feedback + audit log | | |
| MTTR report | | |

### Endpoints

`POST /analyze` · `POST /feedback` · `GET /tickets/search` · `POST /tickets/{id}/resolve` · `GET /metrics/mttr` · `GET /audit/export`

### 6-hour schedule (team of 3–4)

| Time | Backend / ML | Frontend | Data / Eval |
|------|-------------|----------|-------------|
| **0:00–0:30** | Repo, Postgres + pgvector, tables, FastAPI skeleton, test LLM key | Vite + React skeleton, API client | Download dataset, map fields |
| **0:30–1:30** | Ingestion: embed tickets + KB, load | Ticket form, results layout with fake data | Timestamps, KB articles, duplicate pairs; train classifier |
| **1:30–3:00** | `/analyze`: classify → search → LLM → citation check → confidence | Evidence cards, confidence badge, escalation banner | Eval script: accuracy, duplicate-search quality |
| **3:00–4:30** | `/feedback`, `/resolve`, `/search`, events, MTTR | Feedback buttons, search + filters, MTTR view | Confusion matrix, tune thresholds |
| **4:30–5:15** | Bug fixes, wiring | Polish | **3 worked examples** + eval report |
| **5:15–6:00** | README, demo rehearsal, buffer | | |

**Rule: by 3:00, a ticket must go through the whole system and show up in the UI.**

### Before the clock starts (if allowed)

- Download and check the dataset.
- Get both LLM API keys and test structured output.
- Pull the pgvector Docker image and the embedding model.
- Agree on the `/analyze` response format.

---

## 7. User: "Generate a high level design for this with separate components clearly"

**Assistant:**

# High-Level Design: IT Ticket Analysis & Resolution Assistant

### 1. System context

```
   ┌──────────────┐        ┌───────────────────────────┐        ┌──────────────────┐
   │ Support      │  HTTPS │  Ticket Assistant         │  HTTPS │ LLM provider     │
   │ analyst      ├───────►│  (React + FastAPI +       ├───────►│ (Groq / Gemini,  │
   │ (browser)    │◄───────┤   Postgres/pgvector)      │◄───────┤  free tier)      │
   └──────────────┘        └─────────────┬─────────────┘        └──────────────────┘
                                         │ one-time load
                               ┌─────────▼─────────┐
                               │ Public dataset +  │
                               │ generated KB/data │
                               └───────────────────┘
```

The analyst only gets advice. Closing tickets, automatic fixes and writing to a live ticketing system are out of scope.

### 2. Component view

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ PRESENTATION  (React + Vite)                                                 │
│  [P1 Analyze page]  [P2 Search page]  [P3 Metrics page]  [P4 API client]     │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     │ REST / JSON
┌────────────────────────────────────▼─────────────────────────────────────────┐
│ API LAYER  (FastAPI)                                                         │
│  [A1 Routers]   [A2 Request context: role, request_id]   [A3 Schemas]        │
└───────┬──────────────────────┬──────────────────────┬────────────────────────┘
        │                      │                      │
┌───────▼──────────────────────▼──────┐   ┌───────────▼─────────────────────────┐
│ ANALYSIS PIPELINE (orchestrated)    │   │ DOMAIN SERVICES                     │
│  C1 Preprocessor                    │   │  S1 Search service                  │
│  C2 Classifier                      │   │  S2 Feedback service                │
│  C3 Retriever (hybrid)              │   │  S3 Resolution & learning service   │
│  C4 Recommender (LLM)               │   │  S4 Audit service                   │
│  C5 Evidence validator              │   │  S5 MTTR service                    │
│  C6 Confidence gate                 │   │                                     │
│  C0 Pipeline orchestrator           │   │                                     │
└───────┬─────────────────────────────┘   └───────────┬─────────────────────────┘
        │                                             │
┌───────▼─────────────────────────────────────────────▼────────────────────────┐
│ INFRASTRUCTURE ADAPTERS                                                      │
│  [I1 Embedding service]  [I2 LLM gateway]  [I3 Repository / DB access]       │
│  [I4 Model store]        [I5 Config]                                         │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼──────────────────────────────────────────┐
│ DATA  (Postgres 16 + pgvector)                                               │
│  tickets · kb_articles · kb_chunks · analyses · feedback · ticket_events     │
└──────────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────────┐
│ OFFLINE TOOLING  (scripts, run before/at start)                              │
│  [O1 Dataset prep]  [O2 KB generator]  [O3 Ingestion]  [O4 Classifier        │
│   training]  [O5 Eval-set builder]  [O6 Evaluation runner]                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

**Dependency rules:**
- Presentation → API → Pipeline/Services → Adapters → Data. Nothing skips a layer.
- Pipeline components never call each other directly; only the orchestrator (C0) chains them.
- Only I2 talks to the LLM, and only I3 talks to the database.

### 3. Component catalogue

#### Presentation (React)

| ID | Component | Responsibility | FR |
|----|-----------|---------------|----|
| P1 | Analyze page | Ticket form; classification + confidence; similar tickets with duplicate flags; recommendation cards with expandable evidence; escalation banner; feedback buttons | 01–06 |
| P2 | Search page | Search past tickets with filters | 07 |
| P3 | Metrics page | Baseline vs assisted MTTR (by category and priority), feedback statistics | 09 |
| P4 | API client | Typed `fetch` wrapper; sends `X-Role` header | — |

#### API layer (FastAPI)

| ID | Component | Responsibility |
|----|-----------|---------------|
| A1 | Routers | `/analyze`, `/feedback`, `/tickets/search`, `/tickets/{id}`, `/tickets/{id}/resolve`, `/tickets/{id}/events`, `/metrics/mttr`, `/audit/export` |
| A2 | Request context | `request_id`, role → allowed sensitivity levels, CORS |
| A3 | Schemas | Pydantic models: **the contract with the frontend**, frozen at hour 0 |

#### Analysis pipeline

| ID | Component | Input → Output | How | FR |
|----|-----------|---------------|-----|----|
| C0 | Orchestrator | Ticket → `AnalysisResult` | Runs C1→C6, times each step, degrades on failure (LLM down → extractive mode) | — |
| C1 | Preprocessor | Raw ticket → clean text + metadata | Normalise, redact PII (email, phone, IP, tokens), build text to embed | Security |
| C2 | Classifier | Embedding → category, intent, priority + probabilities | Calibrated logistic regression per field; top-2 margin | 01 |
| C3 | Retriever | Embedding + text + filters → ranked candidates | pgvector + full-text, RRF; **duplicates** (all statuses) and **evidence** (resolved tickets + KB chunks) with match reasons | 02, 07 |
| C4 | Recommender | Ticket + evidence → 1–3 resolution paths | One LLM call with JSON schema; steps cite `evidence_ids`; extractive fallback | 03 |
| C5 | Evidence validator | Recommendations + evidence → checked recommendations | Cited IDs must exist and match the excerpt; drops and counts unsupported steps | 04 |
| C6 | Confidence gate | Signals → `HIGH / MEDIUM / LOW` + decision | Classifier probability, top retrieval score, neighbour agreement, citations kept. LOW → clarifying questions or escalation team | 05 |

#### Domain services

| ID | Component | Responsibility | FR |
|----|-----------|---------------|----|
| S1 | Search service | Filtered ticket search (reuses C3) | 07 |
| S2 | Feedback service | `useful / incorrect / unresolved` per match or recommendation | 06 |
| S3 | Resolution & learning | Quality gate on resolve → `is_reference = true` | Loop |
| S4 | Audit service | One record per analysis; redacted JSONL/CSV export | 08 |
| S5 | MTTR service | Events (`created`, `analysed`, `viewed`, `resolved`); baseline vs assisted MTTR | 09 |

#### Infrastructure adapters

| ID | Component | Responsibility |
|----|-----------|---------------|
| I1 | Embedding service | `all-MiniLM-L6-v2` loaded at startup; `embed(texts) → 384-dim vectors` |
| I2 | LLM gateway | `generate_structured(prompt, schema)`; Groq + Gemini; retries, timeouts, backup provider |
| I3 | Repository | All SQL; **access filtering lives here** |
| I4 | Model store | Classifier files + version |
| I5 | Config | `.env` → thresholds, keys, top-k, model names |

#### Offline tooling

| ID | Script | Output |
|----|--------|--------|
| O1 | `prepare_dataset.py` | Filtered English tickets, mapped fields, generated timestamps/environment (flagged) |
| O2 | `generate_kb.py` | ~15 LLM-written KB articles, approved |
| O3 | `ingest.py` | Embeds and loads tickets and KB chunks |
| O4 | `train_classifier.py` | Classifier files + validation metrics |
| O5 | `build_eval_set.py` | Train/test split + paraphrase duplicate pairs |
| O6 | `evaluate.py` | Accuracy, confusion matrix, duplicate-search quality, confidence spread |

### 4. Key flows

**F1: Analyze a ticket**
```
P1 → A1 /analyze → C0
   C1 preprocess → I1 embed
   C2 classify ─────────────────────────────┐
   C3 retrieve (I3, access-filtered) ───────┤
   C4 recommend (I2 LLM) → C5 validate ─────┤
   C6 confidence gate ◄─────────────────────┘
   S4 audit write · S5 event "analysed"
← AnalysisResult → P1 renders
```

**F2: Feedback:** P1 → `/feedback` → S2 stores it; S4 links it to the analysis.

**F3: Resolve and learn:** `/tickets/{id}/resolve` → S5 `resolved` → S3 quality check → embed → `is_reference = true`.

**F4: Metrics:** P3 → `/metrics/mttr` → S5.

### 5. Data model (summary)

| Table | Purpose | Notable columns |
|-------|---------|-----------------|
| `tickets` | History + new tickets | text fields, category/intent/priority, status, sensitivity, `is_synthetic`, `is_reference`, `embedding vector(384)`, `tsv tsvector`, created/resolved_at |
| `kb_articles` / `kb_chunks` | Approved knowledge | approved, version; chunks have `embedding` + `tsv` |
| `analyses` | Audit record | request_id, ticket_id, `result jsonb`, confidence, decision, model versions |
| `feedback` | Analyst decisions | analysis_id, target, verdict, comment |
| `ticket_events` | MTTR | ticket_id, event, at, `assisted` flag |

Indexes: HNSW on embeddings, GIN on full-text columns, B-tree on filter columns.

### 6. Cross-cutting concerns

| Concern | Approach |
|---------|----------|
| Sensitive data | PII redacted in C1; sensitivity filtering in I3; redacted exports |
| Traceability | Every output item carries source IDs and match reasons; audit record recreates any response |
| Degradation | LLM fails → extractive + MEDIUM or lower; no matches → LOW + escalate |
| Transparency | Synthetic/generated fields flagged and stated in the README |
| Observability | `request_id` on every log line; per-step timings in the response |

### 7. Deployment (hackathon)

```
docker compose: postgres+pgvector (port 5432)
uvicorn app.main:app (port 8000)   ← loads embedding + classifier at startup
vite dev server (port 5173)        ← proxies /api to :8000
```

### 8. Ownership

| Person | Components |
|--------|-----------|
| Backend | A1–A3, C0, C1, C6, S2–S5, I3 |
| ML / retrieval | I1, I4, C2, C3, S1, O3, O4 |
| LLM / data | I2, C4, C5, O1, O2, O5, O6 |
| Frontend | P1–P4 |

The A3 schemas are the agreement between all four people, so they must be settled first.

---

## 8. User: "lets start the work where do we start?"

**Assistant:** The machine has Docker 29 with Compose, Python 3.12, uv, Node 24 and npm. The repo is clean.

### Start with the contract, then the skeleton

1. **The API contract (A3 schemas)**
2. **A running skeleton:** Postgres + pgvector, tables, FastAPI, React talking to it.

#### Step 1: Agree on the `/analyze` response (10 min)

```jsonc
{
  "analysis_id": "uuid",
  "ticket": { "id": "...", "title": "...", "description": "...", "service": "...", "environment": "..." },
  "classification": {
    "category": { "label": "Access", "confidence": 0.91 },
    "intent":   { "label": "Incident", "confidence": 0.84 },
    "priority": { "label": "P2", "confidence": 0.67 },
    "explanation": ["neighbours: 8/10 Access", "terms: 'password', 'locked'"]
  },
  "similar_tickets": [
    { "ticket_id": "T-1042", "title": "...", "status": "resolved",
      "score": 0.88, "is_duplicate": true, "match_reasons": ["same service", "semantic 0.88"] }
  ],
  "recommendations": [
    { "title": "Reset AD account lockout",
      "steps": [ { "text": "Unlock account in AD console", "evidence_ids": ["E1", "E3"] } ],
      "confidence": 0.82 }
  ],
  "evidence": [
    { "evidence_id": "E1", "source_type": "ticket", "source_id": "T-1042",
      "excerpt": "...", "score": 0.88, "why_it_supports": "..." }
  ],
  "confidence": {
    "level": "HIGH",                 // HIGH | MEDIUM | LOW
    "signals": { "classifier": 0.91, "top_retrieval": 0.88, "neighbour_agreement": 0.8, "citation_kept": 1.0 },
    "decision": "recommend",         // recommend | recommend_with_caution | escalate
    "clarifying_questions": [],
    "escalation_group": null
  },
  "timings_ms": { "classify": 12, "retrieve": 40, "recommend": 900 }
}
```

Other endpoints:
- `/feedback`: `{analysis_id, target_type, target_id, verdict, comment}`
- `/resolve`: `{resolution_notes}`

#### Step 2: Skeleton (20 min)

```
catalyst-hcltech-nitc/
├── docker-compose.yml        # pgvector/pgvector:pg16
├── backend/
│   ├── pyproject.toml        # uv-managed
│   ├── app/
│   │   ├── main.py           # FastAPI app, CORS, /health
│   │   ├── schemas.py        # the contract above
│   │   ├── db.py             # connection + repository
│   │   ├── api/              # routers (stub /analyze returns mock JSON)
│   │   ├── pipeline/         # preprocess, classify, retrieve, recommend, validate, confidence
│   │   ├── services/         # feedback, resolution, audit, mttr
│   │   └── adapters/         # embeddings, llm gateway
│   ├── sql/schema.sql        # tables + HNSW/GIN indexes
│   └── scripts/              # prepare_dataset, generate_kb, ingest, train, build_eval, evaluate
├── frontend/                 # Vite + React + TS, proxy /api → :8000
└── .env.example              # GROQ_API_KEY, GEMINI_API_KEY, DATABASE_URL
```

At first, `/analyze` returns **mock data in the contract's shape**, so the frontend can be built immediately.

#### Step 3: Split up (minute 30 onwards)

| Person | First task |
|--------|-----------|
| Data / LLM | Download dataset, map fields, generate timestamps; test LLM structured output |
| ML / retrieval | Embedding service, `ingest.py`, then hybrid search |
| Backend | Repository layer; replace mock `/analyze` with the real pipeline |
| Frontend | Analyze page against the mock response |

#### Before any code: check the rules

Does the hackathon allow code written before the 6 hours start? If not, use the time to rehearse: agree on the contract, get API keys, pull `pgvector/pgvector:pg16` and the embedding model, and check the dataset.

---

## 9. User: "export this chat in a md file"

Exported to `docs/project-discussion.md`.
