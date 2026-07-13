# Email Track

Self-owned B2B AI lead generator + automated cold email system. Finds leads,
enriches/scores them deterministically, generates personalized cold emails
with an LLM, and sends + follows up without human touch — while enforcing
compliance and deliverability guardrails in code.

See the original design doc for full architecture and rationale. Summary:

```
[Sources] → Enrich → Score → [DB] → Generate → Compliance gate → Send → Track → Follow-up
   CSV/API/scrape                     LLM         rules (code)     SMTP    IMAP
```

The LLM only writes copy. Who gets emailed, how many, and when to stop are
deterministic, code-enforced rules — see `app/services/compliance.py` and
`app/services/scoring.py`.

## Stack

- **FastAPI** (`app/main.py`, `app/routers/`) — control plane: campaigns,
  lead upload, inbox config, health, public unsubscribe/tracking links.
- **Celery + Redis** (`app/celery_app.py`, `app/tasks/`) — background
  workers for sourcing, enrichment, generation, sending, reply/bounce
  tracking, and follow-ups. Beat drives the recurring stages.
- **Postgres** (`app/models.py`, `migrations/`) — leads, campaigns,
  sequences, messages, events, suppression, inboxes.
- **Adapters** (`app/adapters/`) — Apollo, Hunter, a light directory
  scraper, an LLM client (Anthropic), SMTP, and IMAP. Every adapter falls
  back to a deterministic stub when its API key/credentials aren't
  configured, so the whole pipeline runs and is testable offline.

## Running locally

```bash
cp .env.example .env          # fill in real keys/credentials when ready
docker compose up --build     # postgres, redis, api (:8000), worker, beat
```

Or without Docker, for iterating on the Python code:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head           # needs DATABASE_URL pointed at a real Postgres
uvicorn app.main:app --reload
celery -A app.celery_app worker --loglevel=info   # separate terminal
celery -A app.celery_app beat --loglevel=info      # separate terminal
```

## Tests

```bash
pip install -r requirements.txt
pytest
```

- `tests/unit/` — scoring, compliance gate rules, suppression, warmup ramp
  math, spam linter, email verification, all adapter-free.
- `tests/integration/` — full pipeline (sourcing → enrichment → scoring →
  generation → compliance gate → send) with every external adapter
  stubbed, using an in-memory SQLite database.
- `tests/safety/` — proves a suppressed/unverified lead can never reach
  `sent`, and that the bounce/complaint circuit breaker actually pauses an
  inbox once its threshold is breached.

## Compliance gate

Every generated email must pass ALL of these before it can be queued
(`app/services/compliance.py`) — failing any one is a hard `blocked`, no
override path:

- Physical mailing address present in the body (CAN-SPAM).
- A working, unique-per-recipient unsubscribe link.
- Suppression re-check (also re-checked again immediately before send).
- Spam-trigger phrase / deceptive-subject linter.
- Frequency cap — a lead can't be active in two campaigns at once.

Per-campaign region allow-lists (`app/services/compliance.py:is_region_allowed`)
support GDPR/CASL targeting restrictions, but jurisdiction targeting is
ultimately the operator's responsibility — this is engineering guidance,
not legal advice.

## Sending guardrails

`app/services/warmup.py` ramps a new inbox's daily quota linearly from a
low starting volume to its target over a configurable number of days.
`app/tasks/sending.py` enforces that quota, re-checks suppression right
before each send, and auto-pauses an inbox whose bounce or complaint rate
breaches threshold (`check_circuit_breaker`) or that hits repeated SMTP
failures.
