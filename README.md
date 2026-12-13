# HR Policy Copilot

A chat assistant for employees of Maplecrest Financial, a fictional company. It answers HR policy
questions with citations to the exact clause, and it can check your leave balance and prepare a
leave request, which you confirm before anything is saved.

When the policies don't cover a question, it says so and points to HR. It can't show other
employees' data.

![Demo: a cited policy answer, a refused salary question, and a leave request confirmed by the user](docs/demo.gif)

*Waiting time is cut. Real answers took about 2 to 12 seconds.*

## How it works

```mermaid
flowchart LR
    UI["React UI"] -- "POST /chat" --> Agent["Agent loop (agent.py)"]
    Agent <-- "messages and tool calls" --> Claude["Claude API"]
    Agent -- "search_policies" --> Search["Policy search (retrieval.py)"]
    Agent -- "balance, requests, propose" --> Rules["Leave rules (leave.py)"]
    UI -- "Confirm button: POST /employees/me/leave-requests" --> Rules
    Rules --> DB[(PostgreSQL)]
```

1. Claude receives the question and a list of four tools. It asks for a tool, `agent.py` runs it
   and sends the result back, and this repeats until Claude can answer.
2. Policy search embeds each numbered clause with a small local model, finds the closest matches
   to the question, and returns the whole section around each match.
3. To book leave, Claude calls `propose_leave_request`, which checks the rules and returns a
   preview. The UI shows the preview with a Confirm button.

## Design decisions

- **The model can't submit leave.** It has no tool that writes to the database. Only the Confirm
  button does, and the server checks every rule again at that point.
- **The model can't choose an employee.** The employee id is set on the server and no tool accepts
  one, so a clever prompt can't reach another person's records.
- **Citations are checked.** A citation card appears only if that clause exists and was
  returned by a search in the same turn.
- **The balance is calculated, not stored.** It is the entitlement minus pending and approved days,
  so it can't go out of sync with the requests.
- **Search runs in memory.** There are about 90 clauses, so a vector database would add setup and
  no speed.

## Run it

You need Python 3.12, Node 22, PostgreSQL and an [Anthropic API key](https://platform.claude.com).

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env          # then add your ANTHROPIC_API_KEY
createdb hr_copilot
psql -d hr_copilot -f backend/schema.sql -f backend/seed.sql
```

Start the backend, then the frontend in a second terminal:

```bash
cd backend && ../.venv/bin/uvicorn main:app --reload
```

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:5173. The first question downloads the embedding model, so it is slower.
Running the two SQL files again resets the demo data.

## Tests and evals

```bash
cd backend
../.venv/bin/python -m pytest                        # leave rules and agent loop, no API key
../.venv/bin/python run_evals.py --retrieval-only    # search quality, no API key
../.venv/bin/python run_evals.py                     # all 16 questions through Claude
```

| Check | Result |
|---|---|
| Tests | 20 of 20 pass |
| Retrieval: every needed section is in the top 5 | 12 of 12 |
| Answers: 16 questions end to end | 16 of 16 pass (December 12, 2026, Claude Opus 5.5) |

The answer eval first checks the citations and proposed dates in code, then asks Claude to grade the
wording against the expected answer. It fixes today's date to December 15, 2025, because the
expected "5 days" for January 12 to 16 is only right in 2026.

## Known simplifications

- There is no login. The app always runs as employee 1.
- The full year's vacation is available from January 1. Monthly accrual, carried-over days and
  part-time proration are not calculated.
- Statutory holidays are Ontario's, because the policy doesn't name a province.
- There is no manager approval screen, and the Technology Solutions quarter-end blackout is not
  enforced.
