# Frontend

Analyst UI for the ticket assistant: React 19, Vite, TypeScript, Tailwind v4 and shadcn/ui (Base UI).

## Run

```bash
cd frontend
npm install
cp .env.example .env.local   # optional: set VITE_API_URL (default http://localhost:8000)
npm run dev                  # http://localhost:5173 (or the next free port; the backend allows any origin)
```

The backend must be running (`uv run uvicorn app.main:app --reload` from `backend/`).

## Pages

| Route | API | What it does |
|---|---|---|
| `/` Analyze | `POST /analyze` (`?dry_run=true`) | Ticket form; shows confidence and decision, recommended steps with citations, evidence, classification and similar tickets. Feedback buttons on every part (`POST /feedback`) |
| `/tickets` | `GET /tickets/search`, `GET /taxonomy` | Hybrid search with `q`, or a filtered list. Filters are kept in the URL |
| `/tickets/:id` | `GET /tickets/{id}`, `POST /tickets/{id}/resolve` | Ticket fields, event timeline, analyses, latest analysis, and a resolve form with label correction |
| `/metrics` | `GET /metrics/mttr` | MTTR baseline vs assisted, overall, by priority and by category |
| `/audit` | `GET /audit/export` | Analyses with decision and feedback; download as JSON Lines |

The role picker in the header sets the `X-Role` header (`analyst` or `security`) on every request. A ticket the role can't see returns 404 and is shown as not found.

## Layout

```
src/lib/api.ts              fetch client: X-Role header, FastAPI error messages
src/lib/types.ts            response shapes (mirror backend/app/pipeline.py and services.py)
src/lib/role.tsx            role context, saved in localStorage
src/hooks/use-api.ts        load data for the current role
src/components/analysis-view.tsx   the analysis result, used on Analyze and ticket detail
src/components/ui/          shadcn components
src/pages/                  one file per route
```
