# Administration dashboard

[Phase 4 retrieval, evidence controls, rate configuration and validation](PHASE_4.md)

## Local setup

Run the app PostgreSQL and apply the controlled application migrations:

```powershell
docker compose up -d --wait db
uv run --locked --extra voice alembic upgrade head
uv run --locked --extra voice python -m scripts.create_admin
uv run --locked --extra voice python -m backend.main
```

In another terminal:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd start
```

Open `http://127.0.0.1:4200`. The account command prompts interactively for a username and password; it does not accept a password argument or print the password. The first account must be an administrator. If administrator access is lost, run `uv run --locked --extra voice python -m scripts.create_admin --reset-password`; choose an active admin username shown by the command and set a new password. This revokes that account's existing sessions and records the recovery in the audit log. Provision additional read-only operators with `uv run --locked --extra voice python -m scripts.create_admin --role operator`. Accounts are stored only in application PostgreSQL using Argon2id password hashes.

## Authentication

Administrators and operators use opaque cryptographically random session cookies, stored server-side only as SHA-256 token hashes. Cookies are HttpOnly, SameSite Strict and expire after eight hours. Mutating API requests require a session-bound CSRF token. Failed local sign-ins are rate limited. Only administrators can change knowledge/settings or resolve escalations; operators have read-only dashboard access.

This deployment is still a local development service: do not expose it to the network. Production use requires HTTPS, managed secrets, distributed rate limiting, deployment-specific trusted origins, session revocation/rotation and security review.

## Application PostgreSQL schema

Migration `0002` adds `admin_users`, `admin_sessions`, `conversations`,
`conversation_turns`, `knowledge_entries`, `knowledge_versions`,
`unanswered_questions`, `escalations`, `receptionist_settings` and
`admin_audit_log`. Migration `0003` adds an exact latency sample count, and
`0004` links an administrator-reviewed knowledge draft to its source unanswered
question. The source question remains pending until approval and returns to
pending status if its linked answer is edited.
These tables exist only in the receptionist's PostgreSQL database.
No MariaDB schema or company record is changed.

## API

- `POST /api/v1/admin/auth/login`; `GET /auth/me`; `POST /auth/logout`
- `GET /api/v1/admin/dashboard`
- `GET /api/v1/admin/conversations`; `GET /conversations/{id}`
- `GET /api/v1/admin/vehicles` (approved read-only snapshot projection)
- `GET/POST /api/v1/admin/knowledge`; `PUT /knowledge/{id}`;
  `POST /knowledge/{id}/approve`; `GET /knowledge/{id}/versions`;
  `GET /knowledge/retrieve`
- `GET /api/v1/admin/unanswered`;
  `POST /unanswered/{id}/knowledge` (creates an unapproved draft)
- `GET /api/v1/admin/escalations`; `PATCH /escalations/{id}`
- `GET/PUT /api/v1/admin/settings`
- `GET /api/v1/admin/usage`; `GET /api/v1/admin/audit`

The internal `/internal/approved-knowledge` endpoint requires the local worker
bridge token, accepts no browser Origin, and returns only approved active entries.

## Data retention and cost facts

Audio recordings remain disabled. Conversation transcript text is stored only
when `ENABLE_TRANSCRIPT_STORAGE=true`; unanswered prompts are retained in
redacted form for administrator review. Provider usage fields remain null until
the worker receives that provider metadata. Estimated cost is null unless a
trusted estimate is recorded; actual provider charges are not available.
Configured spending limits are stored as settings but do not yet enforce a
provider billing cap.
