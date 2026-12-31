"""Run with python -m voice_agent.worker from the repository root."""

import asyncio
import logging
import time

from livekit import agents
from livekit.plugins import deepgram, elevenlabs, openai, silero
from openai import AsyncOpenAI
from sqlalchemy.exc import SQLAlchemyError

from backend.admin_records import finish_conversation
from backend.config import settings
from voice_agent.config import AGENT_NAME, VoiceSettings
from voice_agent.monitoring.events import log, observe
from voice_agent.permit import consume
from voice_agent.validation.catalogue import tool_session
from voice_agent.workflows.router import PROMPT, Router


class Receptionist(agents.Agent):
    def __init__(self, router):
        super().__init__(instructions=router.prompt if router else PROMPT)
        self.router = router

    async def llm_node(self, chat_ctx, tools, model_settings):
        messages = [
            {"role": m.role, "content": m.text_content[:300]}
            for m in chat_ctx.items
            if m.type == "message"
            and m.role in ("user", "assistant")
            and m.text_content
        ]
        text = await self.router.respond(messages)
        if text:
            yield text
        if self.router.terminal_error:
            self.router.stop(self.router.terminal_error)


def make_session(cfg, client, language="en"):
    options = agents.APIConnectOptions(max_retry=0, timeout=8)
    return agents.AgentSession(
        stt=deepgram.STT(
            model="nova-3",
            language=language,
            api_key=cfg.deepgram_api_key.get_secret_value(),
        ),
        llm=openai.LLM(model=cfg.openai_llm_model, client=client),
        tts=elevenlabs.TTS(
            model=cfg.elevenlabs_model_id,
            voice_id=cfg.elevenlabs_voice_id,
            api_key=cfg.elevenlabs_api_key.get_secret_value(),
        ),
        vad=silero.VAD.load(),
        user_away_timeout=45,
        turn_handling={
            "turn_detection": agents.inference.TurnDetector(version="v1-mini"),
            "interruption": {
                "enabled": True,
                "mode": "vad",
                "min_duration": 0.5,
                "min_words": 1,
            },
            "preemptive_generation": {"enabled": False},
            "endpointing": {"min_delay": 0.55, "max_delay": 2.5},
        },
        conn_options=agents.SessionConnectOptions(
            stt_conn_options=options, tts_conn_options=options, llm_conn_options=options
        ),
    )


async def entry(ctx: agents.JobContext):
    logging.disable(logging.CRITICAL)
    conversation_id = ""
    try:
        identity, start = consume(ctx.job.room.name)
        cfg = VoiceSettings()
        mode, language, conversation_id = ctx.job.metadata.split(":", 2)
        if (
            not cfg.approved()
            or settings().app_env != "development"
            or mode != cfg.voice_data_mode
            or language not in ("en", "si")
            or (language == "si" and not cfg.enable_sinhala_voice)
            or (cfg.voice_data_mode == "snapshot" and not cfg.enable_snapshot_voice)
        ):
            raise PermissionError
        async with asyncio.timeout(max(0, 300 - (time.time() - start))):
            await run_session(ctx, cfg, identity, language, conversation_id)
    except TimeoutError:
        log("time_limit")
        _finish_failed(conversation_id, "session_timeout")
    except Exception as exc:
        log("session_failure")
        print(type(exc).__name__, flush=True)
        _finish_failed(conversation_id, "session_setup_failure")
    finally:
        ctx.shutdown()


async def run_session(ctx, cfg, identity, language="en", conversation_id=""):
    audio = agents.room_io.AudioInputOptions()
    if cfg.enable_krisp:
        from livekit.plugins import noise_cancellation

        audio.noise_cancellation = noise_cancellation.BVC()
    async with (
        tool_session(),
        AsyncOpenAI(
            api_key=cfg.openai_api_key.get_secret_value(), max_retries=0, timeout=8
        ) as client,
    ):
        session = make_session(cfg, client, language)
        done = asyncio.Event()
        status = "failed"
        error_code = None

        def stop(reason):
            nonlocal status, error_code
            log(reason)
            if reason in {
                "stt_failure",
                "llm_failure",
                "llm_rate_limit",
                "tts_failure",
                "provider_failure",
                "livekit_failure",
                "session_timeout",
                "invalid_tool_response",
            }:
                status = "failed"
                error_code = reason
            elif reason in {"turn_limit", "speech_limit", "silence_timeout"}:
                status = "interrupted"
            done.set()

        session.on(
            "error",
            lambda ev: stop(
                {"stt_error": "stt_failure", "tts_error": "tts_failure"}.get(
                    ev.error.type,
                    "llm_failure"
                    if ev.error.type == "llm_error"
                    else "provider_failure",
                )
            ),
        )

        @ctx.room.on("participant_disconnected")
        def disconnected(participant):
            if participant.identity == identity:
                stop("caller_left")

        @ctx.room.on("disconnected")
        def lost(*args):
            if not done.is_set():
                stop("livekit_failure")

        @session.on("user_state_changed")
        def silence(ev):
            if ev.new_state == "away":
                stop("silence_timeout")

        session.on("close", lambda ev: done.set())
        observe(session, conversation_id)
        router = Router(
            client,
            cfg.openai_llm_model,
            stop,
            cfg.voice_data_mode,
            language,
            conversation_id,
        )
        started = time.monotonic()
        try:
            async with asyncio.timeout(25):
                await ctx.connect()
                await ctx.wait_for_participant(identity=identity)
                await session.start(
                    agent=Receptionist(router),
                    room=ctx.room,
                    record=False,
                    room_options=agents.room_io.RoomOptions(
                        participant_identity=identity,
                        text_input=False,
                        audio_input=audio,
                        close_on_disconnect=True,
                    ),
                )
            if done.is_set():
                return
            status = "completed"
            session.say(
                router.greeting,
                allow_interruptions=True,
            )
            await done.wait()
        except (asyncio.CancelledError, TimeoutError):
            status, error_code = "failed", "session_timeout"
            raise
        finally:
            session.shutdown(drain=False)
            await session.aclose()
            try:
                await asyncio.to_thread(
                    finish_conversation,
                    conversation_id,
                    int(time.monotonic() - started),
                    status,
                    error_code,
                )
            except (SQLAlchemyError, OSError, LookupError, ValueError):
                log("conversation_record_failure")


def _finish_failed(conversation_id: str, error_code: str):
    if not conversation_id:
        return
    try:
        finish_conversation(conversation_id, 0, "failed", error_code)
    except (SQLAlchemyError, OSError, LookupError, ValueError):
        log("conversation_record_failure")


async def main():
    logging.disable(logging.CRITICAL)
    cfg = VoiceSettings()
    if not cfg.approved() or settings().app_env != "development":
        raise PermissionError
    server = agents.AgentServer(
        ws_url=cfg.livekit_url,
        api_key=cfg.livekit_api_key.get_secret_value(),
        api_secret=cfg.livekit_api_secret.get_secret_value(),
        host="127.0.0.1",
        port=0,
        max_retry=0,
        num_idle_processes=0,
    )
    server.rtc_session(agent_name=AGENT_NAME)(entry)
    server.on("worker_registered", lambda *_: log("worker_registered"))
    try:
        await server.run()
    finally:
        await server.aclose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        log("worker_failure")
        raise SystemExit(type(exc).__name__) from None
