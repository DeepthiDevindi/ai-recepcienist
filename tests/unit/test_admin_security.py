import pytest
from pydantic import ValidationError

from backend.admin import SettingsInput
from backend.admin_records import redact


def test_settings_reject_secret_keys_even_nested():
    with pytest.raises(ValidationError):
        SettingsInput(values={"provider_api_key": "never"})
    with pytest.raises(ValidationError):
        SettingsInput(values={"company_name": {"password": "never"}})
    with pytest.raises(ValidationError):
        SettingsInput(values={"unknown_setting": "not accepted"})


def test_settings_accept_only_approved_nonsecret_values():
    config = SettingsInput(
        values={
            "english_greeting": "Hello",
            "opening_hours": None,
            "enabled_capabilities": ["vehicle_search"],
        }
    )
    assert config.values["english_greeting"] == "Hello"


def test_transcript_redaction_covers_email_and_phone():
    result = redact("Call +94 77 123 4567 or send mail to buyer@example.org")
    assert "+94 77 123 4567" not in result
    assert "buyer@example.org" not in result
    assert result.count("[redacted]") == 2
