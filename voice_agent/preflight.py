"""Read provider metadata only. Never send prompts or media."""

import re

import httpx

from voice_agent.config import VoiceSettings


def main():
    c = VoiceSettings()
    if not c.approved() or not re.fullmatch("[A-Za-z0-9]{20}", c.elevenlabs_voice_id):
        raise SystemExit("Check model and voice settings")
    eleven = {"xi-api-key": c.elevenlabs_api_key.get_secret_value()}
    checks = [
        (
            "OpenAI",
            "https://api.openai.com/v1/models/gpt-4.1-mini",
            {"Authorization": "Bearer " + c.openai_api_key.get_secret_value()},
            lambda d: d["id"] == c.openai_llm_model,
        ),
        (
            "Deepgram",
            "https://api.deepgram.com/v1/models",
            {"Authorization": "Token " + c.deepgram_api_key.get_secret_value()},
            lambda d: all(
                any(
                    m.get("canonical_name") == "nova-3-general"
                    and m.get("streaming")
                    and language in m.get("languages", [])
                    for m in d["stt"]
                )
                for language in ("en", "si")
            ),
        ),
        (
            "ElevenLabs model",
            "https://api.elevenlabs.io/v1/models",
            eleven,
            lambda d: any(
                m["model_id"] == c.elevenlabs_model_id and m["can_do_text_to_speech"]
                for m in d
            ),
        ),
        (
            "ElevenLabs voice",
            "https://api.elevenlabs.io/v1/voices/" + c.elevenlabs_voice_id,
            eleven,
            lambda d: d["voice_id"] == c.elevenlabs_voice_id,
        ),
        (
            "ElevenLabs Sinhala",
            "https://api.elevenlabs.io/v1/models",
            eleven,
            lambda d: any(
                m["model_id"] == c.elevenlabs_model_id
                and any(
                    language.get("language_id") == "si"
                    for language in m.get("languages", [])
                )
                for m in d
            ),
        ),
    ]
    passed = True
    with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
        for name, url, headers, check in checks:
            try:
                response = client.get(url, headers=headers)
                ok = response.status_code == 200 and check(response.json())
                print(
                    name,
                    response.status_code,
                    "verified" if ok else "unverified",
                    flush=True,
                )
                passed &= ok
            except Exception as exc:
                print(name, type(exc).__name__, flush=True)
                passed = False
    return passed


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
