import pytest
from pydantic import ValidationError

from backend.config import Settings
from backend.database import application_engine
from voice_agent.config import VoiceSettings


def test_reject_company_alias_and_connection_overrides():
    local = "postgresql+psycopg://receptionist:fixture@127.0.0.1:5433/receptionist"
    with pytest.raises(ValueError):
        application_engine(Settings(database_url=local, company_database_url=local))
    with pytest.raises(ValidationError):
        Settings(database_url=local + "?host=elsewhere")


def test_worker_config_is_validated_separately():
    with pytest.raises(ValidationError) as failure:
        VoiceSettings(livekit_url="canary", openai_api_key="")
    assert "canary" not in str(failure.value)
    assert {"livekit_url", "openai_api_key"} <= {
        e["loc"][0] for e in failure.value.errors()
    }


def test_production_bypasses_development_file(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    (tmp_path / ".env").write_text("DATABASE_URL=invalid")
    assert not settings().database_url.get_secret_value()
