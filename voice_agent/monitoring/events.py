import json
import time
from pathlib import Path
from statistics import median

from sqlalchemy.exc import SQLAlchemyError


def log(event, **values):
    row = json.dumps(
        {
            "event": event,
            **{k: v for k, v in values.items() if isinstance(v, (int, float))},
        }
    )
    print(row, flush=True)
    try:
        with Path("voice-metrics.log").open("a", encoding="utf8") as f:
            f.write(row + "\n")
    except OSError:
        # Diagnostic storage failure must not break session cleanup.
        return


def observe(session, conversation_id=""):
    start = time.monotonic()
    delays = []
    log("session_start")

    @session.on("user_input_transcribed")
    def heard(ev):
        if ev.is_final:
            log("recognition_final")

    @session.on("conversation_item_added")
    def item(ev):
        msg = ev.item
        if getattr(msg, "type", None) != "message":
            return
        m = msg.metrics or {}
        keys = (
            "transcription_delay",
            "end_of_turn_delay",
            "llm_node_ttft",
            "tts_node_ttfb",
            "e2e_latency",
        )
        log(
            "response" if msg.role == "assistant" else "speech",
            **{k: m.get(k) for k in keys},
        )
        if msg.interrupted:
            log("interruption")
        if conversation_id:
            from backend.admin_records import record_metric

            metric_kinds = {
                "transcription_delay": "stt_finalization",
                "llm_node_ttft": "llm_first_token",
                "tts_node_ttfb": "tts_first_audio",
                "e2e_latency": "end_of_speech_to_response",
            }
            for source, kind in metric_kinds.items():
                value = m.get(source)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    try:
                        record_metric(conversation_id, kind, value * 1000)
                    except (SQLAlchemyError, OSError, LookupError, ValueError):
                        log("metric_record_failure")
        if m.get("e2e_latency") is not None:
            delays.append(m["e2e_latency"])

    @session.on("session_usage_updated")
    def usage(ev):
        for m in ev.usage.model_usage:
            if m.type == "tts_usage":
                log(
                    "tts_cumulative",
                    characters=m.characters_count,
                    seconds=m.audio_duration,
                )
                if conversation_id:
                    from backend.admin_records import record_usage

                    try:
                        record_usage(
                            conversation_id,
                            "elevenlabs_characters",
                            m.characters_count,
                        )
                    except (SQLAlchemyError, OSError, LookupError, ValueError):
                        log("usage_record_failure")
            elif m.type == "stt_usage":
                log("stt_cumulative", seconds=m.audio_duration)
                if conversation_id:
                    from backend.admin_records import record_usage

                    try:
                        record_usage(
                            conversation_id, "deepgram_seconds", m.audio_duration
                        )
                    except (SQLAlchemyError, OSError, LookupError, ValueError):
                        log("usage_record_failure")

    @session.on("close")
    def closed(ev):
        log(
            "session_end",
            seconds=time.monotonic() - start,
            median_latency=median(delays) if delays else None,
        )
