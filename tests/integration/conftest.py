"""Admin tests must never place fixture conversations in the working dashboard."""

from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from backend import admin_records, database
from backend.config import settings


@pytest.fixture
def isolated_admin(monkeypatch):
    from pathlib import Path
    from secrets import token_hex

    # Keep the application bridge key out of integration tests and CI.
    original = Path.read_text
    token = token_hex(32)

    def fixture_read(path, *args, **kwargs):
        if path == Path(".snapshot/bridge"):
            return token
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fixture_read)
    cfg = settings()
    if not cfg.database_url.get_secret_value():
        pytest.skip("Requires local PostgreSQL")
    operator = database.application_engine(cfg)
    schema = "test_admin_" + uuid4().hex
    with operator.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    create = database.create_engine

    def isolated(*args, **kwargs):
        kwargs["connect_args"]["options"] += f" -c search_path={schema}"
        return create(*args, **kwargs)

    admin_records.close_engine()
    monkeypatch.setattr(database, "create_engine", isolated)
    try:
        command.upgrade(Config("alembic.ini"), "head")
        with admin_records._engine().connect() as conn:
            assert conn.scalar(text("SELECT current_schema()")) == schema
        yield schema
    finally:
        admin_records.close_engine()
        with operator.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        operator.dispose()
