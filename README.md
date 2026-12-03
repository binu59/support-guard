# SupportGuard

SupportGuard is a portfolio/demo customer-support agent for a fictional
e-commerce store. It answers from approved policy markdown and seeded order
data, can assess return eligibility or request a permitted pre-shipment address
change, and escalates risky or unsupported requests to a reviewer.

The focus is the evaluation harness and server-side guardrails, not a generic
RAG chatbot. **Use dummy data only. This demo is not ready for real customer
data or untrusted public reviewer access.**

## Architecture

```mermaid
flowchart LR
  Browser["React + Vite\nCustomer chat / reviewer panel"]
  API["FastAPI\nChat, verification, reviewer API"]
  Agent["Groq agent\nTool calling + structured output"]
  Rules["Deterministic escalation rules"]
  Registry["Single tool registry\nValidation + server permissions"]
  Retriever["BM25 policy retriever\nMarkdown chunks"]
  DB[("SQLite local\nNeon PostgreSQL production")]
  Eval["Evaluation runner\n71 JSON scenarios"]
  Reports["Markdown comparison reports"]

  Browser --> API
  API --> Agent
  Agent --> Rules
  Agent --> Registry
  Agent --> Retriever
  Registry --> DB
  API --> DB
  Eval --> Agent
  Eval --> DB
  Eval --> Reports
```

The agent can request tools, but the backend validates arguments and enforces
permissions independently. Identity verification is deterministic and happens
only through the **Verify your order** form; chat never collects verification
details. The conversation record is the source of truth for the verified
customer and selected order. Tool invocations are recorded in `tool_call_logs`;
escalation handoff actions are derived from those logs rather than invented by
the model.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer and npm
- A Groq API key for live chat/evaluations
- Optional: a Neon PostgreSQL database for deployment; SQLite is used locally

Secrets belong in environment variables or local `.env` files only. Do not
commit `.env`, API keys, or database credentials.

## Run locally (Windows PowerShell)

Run commands from the repository root (`SupportGuard`). Create the local Python
environment and install backend dependencies:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

If PowerShell blocks activation, use the venv interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Create `.env` from `.env.example` if you do not already have one, then set
`GROQ_API_KEY`. This PowerShell command preserves an existing `.env`:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The default database is `supportguard.db` in the repository root. Set up the
database schema and fictional customers/orders, then start the API:

```powershell
$env:PYTHONPATH = "$PWD\backend"
python -m app.db.seed
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Keep that terminal open. Check `http://localhost:8000/health` and browse the
API at `http://localhost:8000/docs`.

In a second terminal, start the frontend:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. The frontend defaults to the local API at
`http://localhost:8000`; override it with `VITE_API_BASE_URL` when needed.
Because the API key is required only for Groq requests, `/health` can succeed
even when chat is not configured.

## Tests and evaluation

From the repository root:

```powershell
python -m pytest -q
$env:PYTHONPATH = "$PWD\backend"
python -m app.eval.runner --validate-only
```

The evaluation set contains **71 fictional scenarios** in
[`eval/cases/supportguard_cases.json`](./eval/cases/supportguard_cases.json).
Run a small live smoke evaluation before spending Groq quota on the full set:

```powershell
python -m app.eval.runner --version v1 --notes "initial baseline" --limit 3
python -m app.eval.runner --version v1-full --notes "full baseline"
```

Each case runs against an isolated, newly seeded SQLite database. Run metadata
and case results are saved to the configured application database; reports are
written to `eval/reports/` and are intentionally git-ignored.

Metrics include correct resolution rate, wrong-action rate, escalation
precision/recall, simulated reopen rate, and reviewer acceptance rate. Reopen
simulation sends a generic follow-up when an agent resolves a case that failed
its expected outcome/tool/database assertions. Reviewer acceptance is based on
saved `reviewer_decisions`; before review decisions exist, that metric is `0`.

### Current validation status

| Check | Result |
|---|---|
| Evaluation case file validation | 71 cases validated |
| Backend automated tests | 48 passed |
| Live Groq evaluation run | Not run; no live performance metrics claimed |
| Frontend production build | Passed with `npm run build` |

These are implementation checks, not a measured agent-quality baseline. Run the
live evaluation and retain its generated report before claiming performance
results.

## Deploy

### 1. Prepare Neon

Create a Neon project and copy its connection string from the Neon dashboard.
The SQLAlchemy URL must use the installed psycopg v3 driver, for example:

```text
postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

Before deploying, initialize the schema and dummy catalog once against Neon.
From the repository root, set `DATABASE_URL` in your private local environment
to the Neon URL, then run:

```powershell
$env:PYTHONPATH = "$PWD\backend"
python -m app.db.seed
```

Do not use the SQLite default for a hosted Render instance: its filesystem is
ephemeral and local data can be lost when the service restarts or redeploys.
Keep Neon credentials out of source control and clear temporary shell
environment values when finished.

### 2. Deploy the API to Render

The root [`render.yaml`](./render.yaml) creates a free Docker web service using
the repository-root [`Dockerfile`](./Dockerfile), and configures `/health` as
the health check. In Render, supply these environment variables when prompted:

- `DATABASE_URL`: Neon SQLAlchemy psycopg URL
- `GROQ_API_KEY`: Groq API key
- `CORS_ORIGINS`: the exact Vercel site origin, e.g.
  `https://your-project.vercel.app`

`GROQ_MODEL` defaults in the Blueprint to `openai/gpt-oss-120b`. Render injects
`PORT`; do not hardcode a different production port. The backend image does not
seed the database at startup.

### 3. Deploy the frontend to Vercel

Import the repository in Vercel and set **Root Directory** to `frontend`.
[`frontend/vercel.json`](./frontend/vercel.json) configures the Vite build and
static output directory. Set this Vercel environment variable for Production
(and Preview if desired):

```text
VITE_API_BASE_URL=https://YOUR-RENDER-SERVICE.onrender.com
```

Redeploy the frontend after changing the value. Add the deployed frontend
origin to Render's `CORS_ORIGINS`; use comma-separated origins if multiple are
needed. Never put `GROQ_API_KEY` or `DATABASE_URL` in Vercel frontend
environment variables.

## Cold starts and limitations

Render's free web service may sleep while idle. The first request can be slow;
the chat UI displays a “waking up the support server” state while polling
`/health`, then offers a retry if the service does not become available in
time. Keep `/health` reachable so the frontend can detect readiness.

This is a demo, not a production-ready support system:

- Reviewer endpoints do not currently require authentication or authorization.
- The API does not include user accounts, rate limiting, or abuse protection.
- There is no schema-migration framework; `create_all` is used by the seed
  script for initial setup, not for evolving an existing production schema.
- Review the current Groq model lifecycle and Render/Neon free-tier limits
  before relying on any provider configuration.
- Use only fictional records. Do not enter real names, addresses, order details,
  payment information, credentials, or other personal data.

## Project layout

- `backend/app/agent/` — Groq orchestration and deterministic escalation
- `backend/app/tools/` — validated, permission-checked, logged tools
- `backend/app/retrieval/` — retriever protocol and BM25 implementation
- `backend/app/policies/` — approved markdown policy documents
- `backend/app/api/` — FastAPI customer and reviewer endpoints
- `backend/app/eval/` — evaluation loading, metrics, and CLI runner
- `backend/tests/` — backend unit and API tests
- `eval/cases/` — fictional evaluation scenarios
- `frontend/` — React/Vite customer chat and reviewer panel
