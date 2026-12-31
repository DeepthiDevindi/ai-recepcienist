import re
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class VoiceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        hide_input_in_errors=True, extra="ignore", env_file=".env"
    )
    language: Literal["en", "si"] = "en"
    livekit_url: str = Field(pattern=r"^wss://.+")
    livekit_api_key: SecretStr = Field(min_length=1)
    livekit_api_secret: SecretStr = Field(min_length=1)
    deepgram_api_key: SecretStr = Field(min_length=1)
    openai_api_key: SecretStr = Field(min_length=1)
    openai_llm_model: str = Field(min_length=1)
    elevenlabs_api_key: SecretStr = Field(min_length=1)
    elevenlabs_model_id: str = Field(min_length=1)
    elevenlabs_voice_id: str = Field(min_length=1)
    enable_paid_api_tests: bool = False
    voice_data_mode: Literal["synthetic", "snapshot"] = "synthetic"
    enable_snapshot_voice: bool = False
    enable_krisp: bool = False
    enable_sinhala_voice: bool = False

    def approved(self):
        return (
            self.openai_llm_model == "gpt-4.1-mini"
            and self.elevenlabs_model_id == "eleven_flash_v2_5"
            and bool(
                re.fullmatch(r"wss://[A-Za-z0-9-]+\.livekit\.cloud/?", self.livekit_url)
            )
        )


AGENT_NAME = "abc-receptionist"
