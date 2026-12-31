import time
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from backend.config import Settings
from backend.integrations.company_data import Lookup, Search
from backend.main import create_app
from backend.tools.demo import Hardware
from voice_agent.config import AGENT_NAME, VoiceSettings
from voice_agent.permit import consume
from voice_agent.validation.reply import CLARIFY, UNKNOWN, Action, Conversation, speak
from voice_agent.workflows.router import Router


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for k, v in dict(
        LIVEKIT_URL="wss://fixture.livekit.cloud",
        LIVEKIT_API_KEY="fixture",
        LIVEKIT_API_SECRET="x" * 40,
        OPENAI_LLM_MODEL="gpt-4.1-mini",
        OPENAI_API_KEY="test",
        DEEPGRAM_API_KEY="test",
        ELEVENLABS_API_KEY="test",
        ELEVENLABS_VOICE_ID="x" * 20,
        ELEVENLABS_MODEL_ID="eleven_flash_v2_5",
    ).items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ENABLE_PAID_API_TESTS", raising=False)
    return VoiceSettings()


def test_missing(config, monkeypatch):
    assert config.approved() and not config.enable_paid_api_tests
    monkeypatch.delenv("DEEPGRAM_API_KEY")
    with pytest.raises(ValidationError):
        VoiceSettings()


@pytest.mark.asyncio
async def test_token(config):
    from pathlib import Path

    import jwt

    url = "/api/v1/voice/session"
    headers = {"Origin": "http://127.0.0.1:4200", "X-Receptionist": "browser"}
    for env in ["production", "development"]:
        app = create_app(Settings(app_env=env))
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1:8080"
        ) as client:
            assert (await client.post(url, headers=headers)).status_code == (
                404 if env == "production" else 403
            )
            if env == "production":
                continue
            Path(".env").write_text("ENABLE_PAID_API_TESTS=true\n")
            assert (await client.post(url)).status_code == 403
            assert (
                await client.post(url, headers=headers, json={"room": "other"})
            ).status_code == 403
            response = await client.post(url, headers=headers)
            assert response.status_code == 200
            token = jwt.decode(response.json()["token"], "x" * 40, algorithms=["HS256"])
            assert token["exp"] <= time.time() + 61
            assert token["video"]["canPublishSources"] == ["microphone"]
            assert not token["video"]["canPublishData"]
            assert token["roomConfig"]["agents"][0]["agentName"] == AGENT_NAME
            assert (await client.post(url, headers=headers)).status_code == 403
            with pytest.raises(PermissionError):
                consume("other")
            assert consume(token["video"]["room"])[0] == token["sub"]
            with pytest.raises(FileNotFoundError):
                consume(token["video"]["room"])


def action(intent, product="", quantity=1):
    return Action(intent=intent, product=product, quantity=quantity)


def test_demo():
    data = Hardware()
    for query, amount, count in [
        ("cement", 2350, 245),
        ("pvc pipe", 780, 85),
        ("paint", 4500, 30),
    ]:
        (item,) = data.search(Search(tenant="demo", query=query))
        assert item.count == count
        key = Lookup(tenant="demo", code=item.code)
        assert data.price(key).amount == amount
        assert data.total(key, 20).amount == 20 * amount
    assert speak("P20 20 mm") == "P20 twenty millimetres"
    with pytest.raises(ValidationError):
        action("price", "cement", 0)


def test_memory():
    c = Conversation()
    assert "two hundred and forty five" in c.reply(
        action("stock", "cement"), "Do you have cement?"
    )
    assert "two thousand three hundred and fifty" in c.reply(
        action("price"), "How much is one bag?"
    )
    assert "forty seven thousand" in c.reply(
        action("total", "", 20), "What about twenty bags?"
    )
    assert "nine AM to one PM" in c.reply(action("hours"), "Sunday?")
    assert Conversation().reply(action("price"), "How much?") == CLARIFY
    assert c.reply(action("price", "drill"), "drill?") == UNKNOWN
    assert c.reply(action("price", "all"), "all") == CLARIFY
    assert c.reply(action("stock", "cement"), "do you have nails?") == UNKNOWN


@pytest.mark.asyncio
async def test_provider_failure(config):
    create = AsyncMock(side_effect=TimeoutError())
    failures = []
    r = Router(
        Obj(chat=Obj(completions=Obj(create=create))),
        config.openai_llm_model,
        failures.append,
    )
    assert await r.respond([dict(role="user", content="hello")]) is None
    assert failures == ["openai_failure"]
    create.assert_awaited_once()


@pytest.mark.asyncio
async def test_never_speak_raw_model_output(config):
    message = Obj(content="costs 999 rupees", tool_calls=[])
    create = AsyncMock(return_value=Obj(choices=[Obj(message=message)], usage=None))
    r = Router(
        Obj(chat=Obj(completions=Obj(create=create))), config.openai_llm_model, print
    )
    assert await r.respond([dict(role="user", content="price")]) == UNKNOWN


@pytest.mark.asyncio
async def test_pipeline_constructs_offline(config):
    from openai import AsyncOpenAI

    from voice_agent.worker import Receptionist, make_session

    async with AsyncOpenAI(api_key="fixture", max_retries=0) as client:
        session = make_session(config, client)
        assert session.stt and session.tts and session.vad and session.llm
        assert Receptionist(None).instructions
        await session.aclose()


def test_krisp_local():
    from livekit.agents import room_io
    from livekit.plugins import noise_cancellation

    options = room_io.RoomOptions(
        text_input=False,
        audio_input=room_io.AudioInputOptions(
            noise_cancellation=noise_cancellation.BVC()
        ),
    )
    assert options.audio_input.noise_cancellation is not None


def test_ambiguous_turn():
    c = Conversation()
    assert c.reply(action("price", "paint"), "cement or paint?") == CLARIFY
    assert c.reply(action("price", "exterior paint"), "exterior paint?") == UNKNOWN
