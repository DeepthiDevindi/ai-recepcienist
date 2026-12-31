"""Minimal redacted voice-session telemetry stored in application PostgreSQL."""

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from functools import lru_cache
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import application_engine

_PII = re.compile(
    r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)"
)
_UNANSWERED = (
    "I can't confirm that from the vehicle snapshot.",
    "I can't confirm a customer price.",
    "I can't confirm current availability.",
    "The snapshot doesn't confirm a listing status.",
    "මට එම වාහන තොරතුර දත්ත මාලාවෙන් තහවුරු කළ නොහැක.",
    "පාරිභෝගික මිල දත්ත මාලාවෙන් තහවුරු කළ නොහැක.",
    "දත්ත මාලාවෙන් තහවුරු කළ නොහැක",
)
_LOOKUP_TOOLS = {"search", "specifications", "availability", "knowledge"}
_ESCALATION_REASONS = {
    "customer_requested_human",
    "unverified_price",
    "current_availability",
    "complaint",
    "unsupported_service",
    "unverified_answer",
}
_METRIC_KINDS = {
    "stt_finalization",
    "llm_response",
    "llm_first_token",
    "tool_execution",
    "tts_first_audio",
    "end_of_speech_to_response",
    "router_response",
}
_USAGE_COLUMNS = {
    "deepgram_seconds": "deepgram_audio_seconds",
    "elevenlabs_characters": "elevenlabs_characters",
}


@lru_cache(maxsize=1)
def _engine():
    return application_engine(settings())


def redact(value: str) -> str:
    if re.search(
        r"(?i)\b(?:password|credential|secret|bearer|token|api[ _-]?key|nic|chassis)\b|sk-[a-zA-Z0-9_-]{10,}",
        value,
    ):
        return "[redacted sensitive content]"
    return _PII.sub("[redacted]", value[:3000])


def record_turn(
    conversation_id: str,
    question: str,
    response: str,
    tool: str | None,
    latency_ms: int,
    input_tokens: int | None,
    output_tokens: int | None,
    transcript_storage: bool,
    *,
    lookup_result: bool | None = None,
    unanswered_reason: str | None = None,
    error_code: str | None = None,
    evidence_ids: tuple[str, ...] | list[str] = (),
    escalation_reason: str | None = None,
    escalation_priority: str = "normal",
):
    if len(evidence_ids) > 10 or any(
        not isinstance(item, str) or not item or len(item) > 64 for item in evidence_ids
    ):
        raise ValueError("Invalid evidence reference")
    if error_code is not None and not re.fullmatch(r"[a-z0-9_]{1,80}", error_code):
        raise ValueError("Invalid error code")
    if escalation_reason is not None and escalation_reason not in _ESCALATION_REASONS:
        raise ValueError("Invalid escalation reason")
    if escalation_priority not in {"normal", "high", "urgent"}:
        raise ValueError("Invalid escalation priority")
    unavailable = unanswered_reason is not None or any(
        marker.lower() in response.lower() for marker in _UNANSWERED
    )
    if lookup_result is None and tool in _LOOKUP_TOOLS:
        lookup_result = not unavailable
    safe_question = redact(question)
    now = datetime.now(timezone.utc)
    with Session(_engine()) as db:
        result = db.execute(
            text(
                """UPDATE conversations SET question_count=question_count+1,
                successful_lookups=successful_lookups+:success,
                failed_lookups=failed_lookups+:failed,
                unanswered_count=unanswered_count+:unanswered,
                response_latency_ms=CASE WHEN response_count=0 THEN :latency
                ELSE ((response_latency_ms*response_count)+:latency)/(response_count+1) END,
                response_count=response_count+1,
                openai_input_tokens=COALESCE(openai_input_tokens,0)+COALESCE(:input,0),
                openai_output_tokens=COALESCE(openai_output_tokens,0)+COALESCE(:output,0),
                error_code=COALESCE(:error_code,error_code)
                WHERE id=:id"""
            ),
            {
                "success": int(lookup_result is True),
                "failed": int(lookup_result is False),
                "unanswered": int(unavailable),
                "latency": max(0, latency_ms),
                "input": input_tokens,
                "output": output_tokens,
                "error_code": error_code,
                "id": conversation_id,
            },
        )
        if not result.rowcount:
            raise LookupError("Conversation telemetry target does not exist")
        db.execute(
            text(
                """INSERT INTO conversation_turns
                (id,conversation_id,created_at,question,response,tool_name,
                unanswered_reason,error_code,evidence_ids)
                VALUES (:turn,:conversation,:now,:question,:response,:tool,
                :reason,:error_code,CAST(:evidence_ids AS JSON))"""
            ),
            {
                "turn": str(uuid4()),
                "conversation": conversation_id,
                "now": now,
                "question": safe_question
                if transcript_storage or unavailable
                else None,
                "response": redact(response) if transcript_storage else None,
                "tool": tool,
                "reason": (unanswered_reason or "not_verified_in_approved_sources")
                if unavailable
                else None,
                "error_code": error_code,
                "evidence_ids": json.dumps(list(evidence_ids)),
            },
        )
        if unavailable:
            digest = hashlib.sha256(safe_question.lower().encode()).hexdigest()
            existing = db.execute(
                text(
                    """SELECT id FROM unanswered_questions WHERE question_hash=:hash
                    AND status='open' AND conversation_id=:conversation LIMIT 1"""
                ),
                {"hash": digest, "conversation": conversation_id},
            ).scalar_one_or_none()
            if existing:
                db.execute(
                    text(
                        "UPDATE unanswered_questions SET occurrences=occurrences+1 WHERE id=:id"
                    ),
                    {"id": existing},
                )
            else:
                lowered = question.casefold()
                category = next(
                    (
                        name
                        for name, terms in (
                            ("pricing", ("price", "how much", "මිල", "කීය")),
                            ("availability", ("available", "availability", "stock")),
                            ("warranty", ("warranty", "guarantee", "වගකීම")),
                            ("services", ("service", "appointment", "සේවා")),
                            ("contact", ("contact", "phone", "email", "දුරකථන")),
                        )
                        if any(term in lowered for term in terms)
                    ),
                    "vehicle_information",
                )
                db.execute(
                    text(
                        """INSERT INTO unanswered_questions
                        (id,conversation_id,question_hash,question_redacted,category,reason,
                        occurrences,status,created_at)
                        VALUES (:id,:conversation,:hash,:question,:category,
                        :reason,1,'open',:now)"""
                    ),
                    {
                        "id": str(uuid4()),
                        "conversation": conversation_id,
                        "hash": digest,
                        "question": safe_question,
                        "category": category,
                        "reason": unanswered_reason
                        or "not_verified_in_approved_sources",
                        "now": now,
                    },
                )
        if escalation_reason is not None:
            escalation_id = str(uuid4())
            db.execute(
                text(
                    """INSERT INTO escalations
                    (id,reference,conversation_id,reason,priority,status,created_at)
                    SELECT :id,:reference,CAST(:conversation AS varchar(36)),
                    CAST(:reason AS varchar(160)),:priority,'open',:now
                    WHERE NOT EXISTS (
                        SELECT 1 FROM escalations
                        WHERE conversation_id=CAST(:conversation AS varchar(36))
                        AND reason=CAST(:reason AS varchar(160))
                        AND status IN ('open','in_progress')
                    )"""
                ),
                {
                    "id": escalation_id,
                    "reference": "ESC-" + escalation_id[:8].upper(),
                    "conversation": conversation_id,
                    "reason": escalation_reason,
                    "priority": escalation_priority,
                    "now": now,
                },
            )
        db.commit()


def estimate_cost(db, conversation_id):
    # Explicit deployment rates in USD. Never infer a price from usage alone.
    cfg = settings()
    rates = (
        cfg.gpt_input_per_million,
        cfg.gpt_output_per_million,
        cfg.stt_per_minute,
        cfg.tts_per_thousand,
        cfg.media_per_minute,
    )
    if any(x is None for x in rates):
        return
    db.execute(
        text("""UPDATE conversations SET estimated_cost_usd=
        openai_input_tokens * :i / 1000000 + openai_output_tokens * :o / 1000000
        + deepgram_audio_seconds * :stt / 60 + elevenlabs_characters * :tts / 1000
        + livekit_session_seconds * :media / 60
        WHERE id=:id AND ended_at IS NOT NULL"""),
        dict(
            id=conversation_id,
            **dict(zip(("i", "o", "stt", "tts", "media"), rates, strict=True)),
        ),
    )


def record_usage(conversation_id: str, kind: str, amount: int | float):
    field = _USAGE_COLUMNS.get(kind)
    if field is None or isinstance(amount, bool) or not math.isfinite(float(amount)):
        raise ValueError("Invalid usage measurement")
    if amount < 0 or (
        kind == "elevenlabs_characters" and not float(amount).is_integer()
    ):
        raise ValueError("Invalid usage measurement")
    sql_type = "NUMERIC(12,3)" if kind == "deepgram_seconds" else "INTEGER"
    with Session(_engine()) as db:
        result = db.execute(
            text(
                f"UPDATE conversations SET {field}=CAST(:amount AS {sql_type}) WHERE id=:id"
            ),
            {"amount": amount, "id": conversation_id},
        )
        if not result.rowcount:
            raise LookupError("Conversation telemetry target does not exist")
        estimate_cost(db, conversation_id)
        db.commit()


def record_metric(conversation_id: str, kind: str, value_ms: float):
    if kind not in _METRIC_KINDS or not math.isfinite(float(value_ms)):
        raise ValueError("Invalid latency measurement")
    if value_ms < 0 or value_ms > 600_000:
        raise ValueError("Latency measurement is outside the allowed range")
    with Session(_engine()) as db:
        result = db.execute(
            text(
                """INSERT INTO conversation_metrics
                (id,conversation_id,kind,value_ms,created_at)
                SELECT :id,CAST(:conversation AS varchar(36)),:kind,:value,now()
                WHERE EXISTS (
                    SELECT 1 FROM conversations
                    WHERE id=CAST(:conversation AS varchar(36))
                )"""
            ),
            {
                "id": str(uuid4()),
                "conversation": conversation_id,
                "kind": kind,
                "value": round(float(value_ms), 3),
            },
        )
        if not result.rowcount:
            raise LookupError("Conversation telemetry target does not exist")
        db.commit()


def finish_conversation(
    conversation_id: str, seconds: int, status: str, error_code: str | None = None
):
    if status not in {"completed", "failed", "interrupted"}:
        status = "failed"
    if error_code is not None and not re.fullmatch(r"[a-z0-9_]{1,80}", error_code):
        raise ValueError("Invalid error code")
    with Session(_engine()) as db:
        result = db.execute(
            text(
                """UPDATE conversations SET ended_at=:now,status=:status,
                duration_seconds=GREATEST(duration_seconds,:seconds),livekit_session_seconds=GREATEST(livekit_session_seconds,:seconds),
                error_code=COALESCE(:error_code,error_code)
                WHERE id=:id"""
            ),
            {
                "now": datetime.now(timezone.utc),
                "status": status,
                "seconds": max(0, seconds),
                "error_code": error_code,
                "id": conversation_id,
            },
        )
        if not result.rowcount:
            raise LookupError("Conversation telemetry target does not exist")
        estimate_cost(db, conversation_id)
        db.commit()


def close_engine():
    if _engine.cache_info().currsize:
        _engine().dispose()
        _engine.cache_clear()
