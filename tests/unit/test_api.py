import pytest
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from backend.config import Settings
from backend.database import application_engine
from backend.main import create_app
from backend.monitoring import logger
from tests import api_client


@pytest.mark.asyncio
async def test_no_credentials(monkeypatch):
    for name in (
        "LIVEKIT_API_KEY",
        "DEEPGRAM_API_KEY",
        "OPENAI_API_KEY",
        "ELEVENLABS_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    async with api_client(
        create_app(Settings(database_url="", app_env="test"))
    ) as client:
        assert (await client.get("/health")).json() == {
            "service": "ai-receptionist",
            "status": "healthy",
            "environment": "test",
        }
        assert (await client.get("/ready")).status_code == 503
        assert (await client.get("/api/v1/status")).json()["phase"] == 1
        assert (await client.get("/docs")).status_code == 404
        assert (
            "access-control-allow-origin"
            not in (
                await client.get("/health", headers={"Origin": "https://example.org"})
            ).headers
        )


@pytest.mark.asyncio
async def test_errors(monkeypatch, caplog):
    monkeypatch.setattr(logger, "handlers", [caplog.handler])
    app = create_app(
        Settings(
            database_url="postgresql+psycopg://receptionist:canary@127.0.0.1:5433/receptionist"
        )
    )

    @app.get("/broken")
    def broken():
        raise RuntimeError("canary")

    def fail(engine):
        raise OperationalError("canary", {}, Exception())

    monkeypatch.setattr("backend.main.ready", fail)
    async with api_client(app) as client:
        for path, code in [("/broken", 500), ("/ready", 503)]:
            result = await client.get(path)
            assert result.status_code == code and "canary" not in result.text
    logs = caplog.text
    assert "request_failed" in logs and "canary" not in logs


def test_config():
    cfg = Settings(company_database_url="canary", database_url="")
    assert cfg.company_database_read_only and not cfg.company_data_source_enabled
    assert "canary" not in repr(cfg)
    with pytest.raises(ValueError):
        application_engine(cfg)
    for args in [
        dict(app_port=0),
        dict(company_database_read_only=False),
        dict(company_data_source_enabled=True),
        dict(database_url="postgresql://canary@external/company"),
    ]:
        with pytest.raises(ValidationError) as e:
            Settings(**args)
        assert "canary" not in str(e.value)
