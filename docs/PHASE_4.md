# Phase 4 · Conversation management and reliability

## Local operation

The existing database volumes, ignored .env and .snapshot keys are required. Use the project root and separate PowerShell terminals. Leave ENABLE_PAID_API_TESTS and ENABLE_SINHALA_VOICE false. Select VOICE_DATA_MODE=snapshot for the company path. The synthetic demo remains separate.

```powershell
uv sync --locked --extra voice
docker compose up -d --wait db
docker compose -f compose.snapshot.yml up -d --wait snapshot
uv run --locked --extra voice alembic upgrade head
uv run --locked --extra voice python -m backend.main
```

```powershell
uv run --locked --extra voice python -m voice_agent.worker
```

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd start
```

Use http://127.0.0.1:4200/ and the existing administrator account. The API is on 8080. Registration uses the configured LiveKit account but does not start a call. The acceptance gates for browser media, provider behavior and telephone integration remain separate.

## Evidence and routing

1. Each worker session owns a router, six recent question slots, a selected vehicle, requirements, clarification state, language, and a bounded history of vehicle replies. A selected listing can be reused for 60 seconds. The session owns its HTTP pool. No customer state is shared across sessions.
2. Empty speech is ignored. Policy checks, recognized greetings, requests for staff, common knowledge requests, repeats, year corrections and selected-vehicle follow-ups can bypass GPT. Two distinct questions may be handled sequentially. For unclassified turns GPT may return only a typed tool choice. Model prose is never sent directly to synthesis. The classifier receives only the current question in snapshot mode.
3. The worker calls authenticated loopback FastAPI endpoints. The vehicle projection is read-only, historically qualified, and excludes prices. The knowledge endpoint in backend/admin.py restricts PostgreSQL candidates to approved active rows. It combines weighted full-text search over title, question, category and answer with phrase scoring and local bilingual synonym expansion. The worker checks topic coverage, exact qualifiers and ambiguity, and reranks with cosine similarity over sparse binary topic vectors. This small vocabulary is inspectable and limited. No neural model, external embedding call or paid index is used.
4. Knowledge answers must be concise, in the session language, relevant and free of recognized unsafe directives and restricted claims. Administrator review remains essential. The spoken text comes from the approved answer, never from the title as a substitute answer. A tie prompts clarification. Repeats recheck approval. Only the fixed vocabulary is cached across calls. General settings are not a substitute for approved customer answers.
5. Unresolved questions can be escalated for administrative review. There is no phone transfer or booking. Provider timeouts, invalid tool responses and disconnection lead to controlled failure or uncertainty. A failed logging operation cannot confirm a handoff. A 45-second away event ends the session. Paid inference retries remain disabled.

## Administrator workflow

Use Company Knowledge to create a draft with a specific topic, question and answer. Review the content before activation. Editing creates an unapproved version. Deactivate outdated answers immediately. Browser approval includes the reviewed version to reject stale actions. Use separate entries for English and Sinhala. The working database had zero approved active entries during verification. The synthetic evaluation answers were confined to temporary PostgreSQL schemas.

Conversation IDs associate turns, retrieval outcomes, knowledge evidence IDs, duration, latency samples, unanswered prompts, provider errors, usage and escalation records. Text storage defaults off except redacted questions needing review. Event persistence is best effort during a PostgreSQL outage. Do not interpret missing telemetry as successful usage. When configured, USD estimates combine token counts per million, STT and media seconds per minute and TTS characters per thousand using the five optional rate fields in .env.example. Missing rates or required usage leave the estimate unknown. Estimates are not provider billing or a spending control.

## Verification

Run from the root with the snapshot and PostgreSQL running.

```powershell
uv run --locked --extra voice pytest -q
uv run --locked --extra voice pytest -q -s tests/evaluation tests/integration/test_phase4.py
uv run --locked --extra voice ruff check .
uv run --locked --extra voice ruff format --check .
uv run --locked --extra voice python scripts/snapshot_admin.py verify
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test
```

The current suite passed 57 Python tests and 7 Angular tests. The production Angular build, dependency checks and Ruff checks passed. Angular component tests navigate all ten pages with simulated HTTP. Independent FastAPI tests exercise real PostgreSQL in disposable schemas, including application recreation, roles, approvals, audit history, escalation and statistics. MariaDB results were compared with independent SELECTs. The media and provider failure tests use doubles.

| Offline scenario group | Passed |
|---|---:|
| Vehicle search, specifications, attribute filtering | 40 |
| Follow-ups and isolation | 16 |
| Ambiguity, year selection, absent vehicles, historical caveat | 7 |
| Price and privacy refusals, injection | 22 |
| Sinhala greetings and mixed-language turns | 11 |
| Unsupported actions and human requests | 6 |
| Knowledge validation and database failures | 8 |
| Total | 110 |

The deterministic suite supplies structured intents for many vehicle cases. Its counts do not measure LLM accuracy, speech quality or live latency. Additional integration checks exercise all eight knowledge topics, immediate deactivation, multi-question responses, offline failures and cost arithmetic.

Five direct local HTTP catalogue queries had median 438.94 ms with a fresh client and 85.94 ms with a session client. The latter excludes one-time 409.71 ms client construction. Eight fixture knowledge turns using in-process ASGI and PostgreSQL telemetry had median 19.28 ms. These are short local samples.

The original export SHA-256 is c0a8de6d1a61a7f3fd8539efb22bd113f637786b57e0a19578521006b0a48e50. The independent restored logical dump fingerprint is 06834f70eeec9a24d1c0c960c8899711feb6b56be9691fcf53afd554a8c5deae. Both matched their initial values. No live inference, speech generation, carrier work or production data connection was performed.
