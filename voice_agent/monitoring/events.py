import json
import time
from pathlib import Path
from statistics import median


def log(event, **values):
    row = json.dumps(
        {
            "event": event,
            **{k: v for k, v in values.items() if isinstance(v, (int, float))},
        }
    )
    print(row, flush=True)
    with Path("voice-metrics.log").open("a", encoding="utf8") as f:
        f.write(row + "\n")


def observe(session):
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
            elif m.type == "stt_usage":
                log("stt_cumulative", seconds=m.audio_duration)

    @session.on("close")
    def closed(ev):
        log(
            "session_end",
            seconds=time.monotonic() - start,
            median_latency=median(delays) if delays else None,
        )
