# Local development

**Phase 1** See [browser voice setup and acceptance](PHASE_1.md) for current commands, one-shot permissions and measurement limits. The initial baseline below describes Phase 0.

Use Python 3.12, uv and Docker Compose with Linux containers. Run from the repository root. Leave APP_ENV unset for local development. Ensure loopback ports 5433 and 8080 are free. Port 5432 was already occupied on the original workstation.

```sh
uv sync --locked --extra voice
uv run --locked --extra voice python scripts/setup.py
docker compose up -d --wait db
uv run --locked --extra voice alembic upgrade head
uv run --locked --extra voice python -m backend.main
```

Skip setup.py when .env exists. It generates a random local password and matching DATABASE_URL once. Keep this file private. Compose uses the password on first volume initialization only. Preserve the file across restarts. If credentials diverge, restore the matching local secret before retrying. Never delete volumes as a repair step.

Check http://127.0.0.1:8080/ready and /docs. Stop the server with Ctrl+C. Stop only this database with `docker compose stop db`. A missing URL allows liveness but prevents readiness and migrations. For a 503 check `docker compose ps` and `uv run --locked --extra voice alembic current`. Never print expanded Compose config or environment variables.

Run the following after migration, with or without a running API.

```sh
uv run --locked --extra voice ruff check .
uv run --locked --extra voice ruff format --check .
uv run --locked --extra voice pytest -q
```

Use `uv run --locked --extra voice pytest tests/unit -q` without Docker. The full suite requires the voice extra. Workflow packages remain deferred. Production deployment is out of scope. Set APP_ENV=production externally to bypass the development file and disable docs. Remote database URLs are deliberately rejected during Phase 0.
