"""PostgreSQL-backed administrator API. Company data remains read-only."""

import hashlib
import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, Request
from pwdlib import PasswordHash
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.integrations.company_data import CompanyError

ORIGIN = "http://127.0.0.1:4200"
SESSION_HOURS = 8
PASSWORDS = PasswordHash.recommended()
LOGIN_FAILURES: dict[str, list[float]] = {}
SENSITIVE_KEY = re.compile(r"(secret|token|password|api.?key|credential)", re.I)
ALLOWED_SETTINGS = {
    "receptionist_name",
    "company_name",
    "company_introduction",
    "business_email",
    "business_phone",
    "branch_locations",
    "opening_hours",
    "available_services",
    "faqs",
    "warranty_policies",
    "customer_service_policies",
    "vehicle_sales_procedures",
    "human_escalation_instructions",
    "default_language",
    "english_greeting",
    "sinhala_greeting",
    "conversation_tone",
    "maximum_conversation_duration_seconds",
    "silence_timeout_seconds",
    "clarification_behavior",
    "out_of_business_hours_behavior",
    "enabled_capabilities",
    "daily_spending_limit_usd",
    "monthly_spending_limit_usd",
}


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class KnowledgeInput(BaseModel):
    category: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=1, max_length=200)
    question: str | None = Field(default=None, max_length=1000)
    answer: str = Field(min_length=1, max_length=5000)


class EscalationResolution(BaseModel):
    status: str = Field(pattern=r"^(resolved|closed)$")
    resolution_notes: str = Field(min_length=1, max_length=2000)


class KnowledgeSearch(BaseModel):
    query: str = Field(min_length=1, max_length=300)


class SettingsInput(BaseModel):
    values: dict[str, object]

    @field_validator("values")
    @classmethod
    def safe_values(cls, values):
        def verify(item):
            if isinstance(item, dict):
                for key, nested in item.items():
                    if SENSITIVE_KEY.search(key) or key.lower() not in ALLOWED_SETTINGS:
                        raise ValueError(
                            "Only approved non-secret settings are supported"
                        )
                    verify(nested)
            elif isinstance(item, list):
                for nested in item:
                    verify(nested)
            elif isinstance(item, str) and len(item) > 5000:
                raise ValueError("Setting value is too long")

        verify(values)
        if values.get("default_language") not in (None, "en", "si"):
            raise ValueError("Unsupported default language")
        for key, minimum, maximum in (
            ("maximum_conversation_duration_seconds", 30, 300),
            ("silence_timeout_seconds", 1, 15),
        ):
            value = values.get(key)
            if value is not None and (
                not isinstance(value, int)
                or isinstance(value, bool)
                or not minimum <= value <= maximum
            ):
                raise ValueError(f"{key} is outside the allowed range")
        capabilities = values.get("enabled_capabilities")
        if capabilities is not None and (
            not isinstance(capabilities, list)
            or any(
                capability
                not in {
                    "vehicle_search",
                    "vehicle_specifications",
                    "snapshot_availability",
                    "approved_knowledge",
                }
                for capability in capabilities
            )
        ):
            raise ValueError("Unsupported customer-facing capability")
        if len(values) > 40:
            raise ValueError("Too many settings")
        return values


def engine_for(request: Request):
    engine = getattr(request.app.state, "engine", None)
    if engine is None:
        raise HTTPException(503, "Application database is unavailable")
    return engine


def audit(db: Session, user_id: str, action: str, resource: str, resource_id=None):
    db.execute(
        text(
            """INSERT INTO admin_audit_log
            (id,user_id,action,resource_type,resource_id,created_at)
            VALUES (:id,:user,:action,:resource,:resource_id,:now)"""
        ),
        {
            "id": str(uuid4()),
            "user": user_id,
            "action": action,
            "resource": resource,
            "resource_id": resource_id,
            "now": datetime.now(timezone.utc),
        },
    )


def identity(request: Request, admin_only=False, csrf=False):
    token = request.cookies.get("admin_session", "")
    if not token:
        raise HTTPException(401, "Administrator sign-in required")
    with Session(engine_for(request)) as db:
        row = (
            db.execute(
                text(
                    """SELECT u.id,u.username,u.role,u.active,s.csrf_token,s.expires_at
                FROM admin_sessions s JOIN admin_users u ON u.id=s.user_id
                WHERE s.token_hash=:hash"""
                ),
                {"hash": hashlib.sha256(token.encode()).hexdigest()},
            )
            .mappings()
            .one_or_none()
        )
    if not row or not row["active"]:
        raise HTTPException(401, "Administrator session is invalid")
    expires = row["expires_at"]
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        raise HTTPException(401, "Administrator session expired")
    if admin_only and row["role"] != "admin":
        raise HTTPException(403, "Administrator role required")
    if csrf and not secrets.compare_digest(
        row["csrf_token"], request.headers.get("x-csrf-token", "")
    ):
        raise HTTPException(403, "CSRF token is invalid")
    return row


def install(app):
    @app.post("/internal/approved-knowledge", include_in_schema=False)
    def approved_knowledge(payload: KnowledgeSearch, request: Request):
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or "origin" in request.headers
        ):
            raise HTTPException(403)
        try:
            expected = Path(".snapshot/bridge").read_text().strip()
        except OSError:
            raise HTTPException(503, "Approved knowledge unavailable") from None
        supplied = request.headers.get("x-worker", "")
        if len(expected) != 64 or not secrets.compare_digest(expected, supplied):
            raise HTTPException(403)
        from backend.knowledge.topics import terms

        tsquery = " | ".join(f"{term}:*" for term in terms(payload.query))
        if not tsquery:
            return {"items": []}
        pattern = "%" + payload.query.replace("%", "\\%").replace("_", "\\_") + "%"
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """WITH eligible AS (
                        SELECT id,category,title,question,answer,version,active,approved,updated_at,
                        to_tsvector('simple',concat_ws(' ',title,question,category)) AS terms,
                        to_tsvector('simple',answer) AS answer_terms
                        FROM knowledge_entries WHERE active=true AND approved=true
                    )
                    SELECT id,category,title,question,answer,version,active,approved,
                    ts_rank_cd(terms,to_tsquery('simple',:tsquery))*3
                    + ts_rank_cd(answer_terms,to_tsquery('simple',:tsquery))
                    + CASE WHEN title ILIKE :pattern THEN 1.5
                           WHEN question ILIKE :pattern THEN 1.0 ELSE 0 END AS score
                    FROM eligible
                    WHERE terms @@ to_tsquery('simple',:tsquery)
                    OR answer_terms @@ to_tsquery('simple',:tsquery)
                    OR title ILIKE :pattern OR question ILIKE :pattern
                    ORDER BY score DESC,updated_at DESC LIMIT 20"""
                    ),
                    {"pattern": pattern, "tsquery": tsquery},
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows]}

    @app.post("/api/v1/admin/auth/login")
    def login(payload: Login, request: Request):
        now = time.monotonic()
        peer = request.client.host if request.client else "unknown"
        failures = [
            stamp for stamp in LOGIN_FAILURES.get(peer, []) if now - stamp < 300
        ]
        LOGIN_FAILURES[peer] = failures
        if len(failures) >= 5:
            raise HTTPException(429, "Too many sign-in attempts")
        if request.headers.get("origin") not in (None, ORIGIN):
            raise HTTPException(403, "Unexpected browser origin")
        with Session(engine_for(request)) as db:
            user = (
                db.execute(
                    text(
                        "SELECT id,password_hash,role,active FROM admin_users WHERE username=:username"
                    ),
                    {"username": payload.username},
                )
                .mappings()
                .one_or_none()
            )
            if (
                user is None
                or not user["active"]
                or not PASSWORDS.verify(payload.password, user["password_hash"])
            ):
                LOGIN_FAILURES[peer].append(now)
                raise HTTPException(401, "Invalid username or password")
            LOGIN_FAILURES.pop(peer, None)
            raw_token = secrets.token_urlsafe(32)
            csrf_token = secrets.token_urlsafe(32)
            db.execute(
                text(
                    """INSERT INTO admin_sessions
                    (id,user_id,token_hash,csrf_token,expires_at,created_at)
                    VALUES (:id,:user,:hash,:csrf,:expires,:created)"""
                ),
                {
                    "id": str(uuid4()),
                    "user": user["id"],
                    "hash": hashlib.sha256(raw_token.encode()).hexdigest(),
                    "csrf": csrf_token,
                    "expires": datetime.now(timezone.utc)
                    + timedelta(hours=SESSION_HOURS),
                    "created": datetime.now(timezone.utc),
                },
            )
            audit(db, user["id"], "login", "admin_session")
            db.commit()
        response = {
            "username": payload.username,
            "role": user["role"],
            "csrf_token": csrf_token,
            "expires_in_seconds": SESSION_HOURS * 3600,
        }
        from fastapi.responses import JSONResponse

        result = JSONResponse(response, headers={"Cache-Control": "no-store"})
        result.set_cookie(
            "admin_session",
            raw_token,
            max_age=SESSION_HOURS * 3600,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
            path="/api/v1/admin",
        )
        return result

    @app.get("/api/v1/admin/auth/me")
    def me(request: Request):
        user = identity(request)
        return {
            "username": user["username"],
            "role": user["role"],
            "csrf_token": user["csrf_token"],
        }

    @app.post("/api/v1/admin/auth/logout")
    def logout(request: Request):
        user = identity(request, csrf=True)
        with Session(engine_for(request)) as db:
            db.execute(
                text("DELETE FROM admin_sessions WHERE token_hash=:hash"),
                {
                    "hash": hashlib.sha256(
                        request.cookies["admin_session"].encode()
                    ).hexdigest()
                },
            )
            audit(db, user["id"], "logout", "admin_session")
            db.commit()
        from fastapi.responses import JSONResponse

        result = JSONResponse({"status": "signed_out"})
        result.delete_cookie("admin_session", path="/api/v1/admin")
        return result

    @app.get("/api/v1/admin/dashboard")
    def dashboard(request: Request):
        identity(request)
        engine = engine_for(request)
        with Session(engine) as db:
            totals = (
                db.execute(
                    text(
                        """SELECT COUNT(*) AS conversations,
                    COUNT(*) FILTER (WHERE status='completed') AS completed,
                    (SELECT count(*) FROM unanswered_questions WHERE status='open') AS unanswered,
                    COALESCE(SUM(successful_lookups),0) AS successful_lookups,
                    COALESCE(SUM(failed_lookups),0) AS failed_lookups,
                    AVG(duration_seconds) AS avg_duration_seconds,
                    AVG(response_latency_ms) AS avg_response_latency_ms,
                    SUM(estimated_cost_usd) AS estimated_cost_usd
                    FROM conversations"""
                    )
                )
                .mappings()
                .one()
            )
            languages = (
                db.execute(
                    text(
                        "SELECT language,COUNT(*) AS count FROM conversations GROUP BY language"
                    )
                )
                .mappings()
                .all()
            )
            recent = (
                db.execute(
                    text(
                        """SELECT id,started_at,language,status,duration_seconds,
                    question_count,unanswered_count,error_code
                    FROM conversations ORDER BY started_at DESC LIMIT 10"""
                    )
                )
                .mappings()
                .all()
            )
            db_ready = bool(db.scalar(text("SELECT 1")))
        company_ready = False
        try:
            from backend.integrations.company_data.catalogue import reader_engine

            with reader_engine().connect() as reader:
                company_ready = reader.scalar(text("SELECT 1")) == 1
        except (OSError, SQLAlchemyError):
            company_ready = False
        return {
            "operational": True,
            "application_database": "connected" if db_ready else "unavailable",
            "company_database_snapshot": "connected"
            if company_ready
            else "unavailable",
            "provider_status": "runtime health not probed",
            "totals": dict(totals),
            "languages": {row["language"]: row["count"] for row in languages},
            "recent": [dict(row) for row in recent],
        }

    @app.get("/api/v1/admin/conversations")
    def conversations(
        request: Request,
        query: str = "",
        language: str = "",
        status: str = "",
        limit: int = 50,
        offset: int = 0,
    ):
        identity(request)
        if language not in ("", "en", "si") or len(query) > 120 or len(status) > 24:
            raise HTTPException(422, "Invalid conversation filter")
        limit = min(max(limit, 1), 100)
        offset = min(max(offset, 0), 100000)
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT id,started_at,ended_at,language,status,duration_seconds,
                    question_count,unanswered_count,successful_lookups,failed_lookups,
                    response_latency_ms,openai_input_tokens,openai_output_tokens,
                    deepgram_audio_seconds,elevenlabs_characters,livekit_session_seconds,
                    estimated_cost_usd,error_code
                    FROM conversations
                    WHERE (:language='' OR language=:language)
                    AND (:status='' OR status=:status)
                    AND (:query='' OR id ILIKE :pattern)
                    ORDER BY started_at DESC LIMIT :limit OFFSET :offset"""
                    ),
                    {
                        "language": language,
                        "status": status,
                        "query": query,
                        "pattern": f"%{query}%",
                        "limit": limit,
                        "offset": offset,
                    },
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}

    @app.get("/api/v1/admin/conversations/{conversation_id}")
    def conversation(conversation_id: str, request: Request):
        identity(request)
        with Session(engine_for(request)) as db:
            row = (
                db.execute(
                    text(
                        """SELECT id,started_at,ended_at,language,status,duration_seconds,
                        question_count,unanswered_count,successful_lookups,failed_lookups,
                        response_latency_ms,openai_input_tokens,openai_output_tokens,
                        deepgram_audio_seconds,elevenlabs_characters,livekit_session_seconds,
                        estimated_cost_usd,error_code FROM conversations WHERE id=:id"""
                    ),
                    {"id": conversation_id},
                )
                .mappings()
                .one_or_none()
            )
            if not row:
                raise HTTPException(404, "Conversation not found")
            turns = (
                db.execute(
                    text(
                        """SELECT id,created_at,question,response,tool_name,
                    unanswered_reason,error_code,evidence_ids FROM conversation_turns
                    WHERE conversation_id=:id ORDER BY created_at"""
                    ),
                    {"id": conversation_id},
                )
                .mappings()
                .all()
            )
            metrics = (
                db.execute(
                    text(
                        """SELECT kind,value_ms,created_at FROM conversation_metrics
                        WHERE conversation_id=:id ORDER BY created_at"""
                    ),
                    {"id": conversation_id},
                )
                .mappings()
                .all()
            )
        return {
            "conversation": dict(row),
            "turns": [dict(turn) for turn in turns],
            "metrics": [dict(metric) for metric in metrics],
        }

    @app.get("/api/v1/admin/knowledge")
    def knowledge(request: Request):
        identity(request)
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT id,category,title,question,answer,active,approved,
                    version,updated_at,updated_by FROM knowledge_entries
                    ORDER BY updated_at DESC LIMIT 200"""
                    )
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows]}

    @app.post("/api/v1/admin/knowledge")
    def create_knowledge(payload: KnowledgeInput, request: Request):
        user = identity(request, admin_only=True, csrf=True)
        now, entry_id = datetime.now(timezone.utc), str(uuid4())
        with Session(engine_for(request)) as db:
            db.execute(
                text(
                    """INSERT INTO knowledge_entries
                    (id,category,title,question,answer,active,approved,version,updated_by,updated_at)
                    VALUES (:id,:category,:title,:question,:answer,false,false,1,:user,:now)"""
                ),
                {
                    "id": entry_id,
                    **payload.model_dump(),
                    "user": user["id"],
                    "now": now,
                },
            )
            db.execute(
                text(
                    """INSERT INTO knowledge_versions
                    (id,entry_id,version,category,title,question,answer,active,approved,changed_by,created_at)
                    VALUES (:id,:entry,1,:category,:title,:question,:answer,false,false,:user,:now)"""
                ),
                {
                    "id": str(uuid4()),
                    "entry": entry_id,
                    **payload.model_dump(),
                    "user": user["id"],
                    "now": now,
                },
            )
            audit(
                db, user["id"], "knowledge_created_draft", "knowledge_entry", entry_id
            )
            db.commit()
        return {"id": entry_id, "status": "draft", "version": 1}

    @app.post("/api/v1/admin/knowledge/{entry_id}/approve")
    def approve_knowledge(
        entry_id: str, request: Request, active: bool = True, version: int | None = None
    ):
        user = identity(request, admin_only=True, csrf=True)
        with Session(engine_for(request)) as db:
            if version is not None:
                current = db.scalar(
                    text(
                        "SELECT version FROM knowledge_entries WHERE id=:id FOR UPDATE"
                    ),
                    {"id": entry_id},
                )
                if current != version:
                    raise HTTPException(
                        409, "Knowledge changed. Refresh and review before approval."
                    )
            result = db.execute(
                text(
                    """UPDATE knowledge_entries SET approved=true,active=:active,
                    updated_by=:user,updated_at=:now WHERE id=:id"""
                ),
                {
                    "active": active,
                    "user": user["id"],
                    "now": datetime.now(timezone.utc),
                    "id": entry_id,
                },
            )
            if not result.rowcount:
                raise HTTPException(404, "Knowledge entry not found")
            source = db.execute(
                text(
                    """SELECT source_unanswered_id,version,answer
                    FROM knowledge_entries WHERE id=:id"""
                ),
                {"id": entry_id},
            ).one()
            db.execute(
                text(
                    """UPDATE knowledge_versions SET approved=true,active=:active
                    WHERE entry_id=:id AND version=:version"""
                ),
                {"active": active, "id": entry_id, "version": source.version},
            )
            if source.source_unanswered_id and active:
                db.execute(
                    text(
                        """UPDATE unanswered_questions SET status='answered',
                        answered_by=:user,approved_answer=:answer WHERE id=:id"""
                    ),
                    {
                        "user": user["id"],
                        "answer": source.answer,
                        "id": source.source_unanswered_id,
                    },
                )
            audit(
                db,
                user["id"],
                "knowledge_approved" if active else "knowledge_deactivated",
                "knowledge_entry",
                entry_id,
            )
            db.commit()
        return {"id": entry_id, "approved": True, "active": active}

    @app.put("/api/v1/admin/knowledge/{entry_id}")
    def update_knowledge(entry_id: str, payload: KnowledgeInput, request: Request):
        user = identity(request, admin_only=True, csrf=True)
        now = datetime.now(timezone.utc)
        with Session(engine_for(request)) as db:
            row = db.execute(
                text(
                    "SELECT version,source_unanswered_id FROM knowledge_entries WHERE id=:id FOR UPDATE"
                ),
                {"id": entry_id},
            ).one_or_none()
            if row is None:
                raise HTTPException(404, "Knowledge entry not found")
            version = row.version + 1
            db.execute(
                text(
                    """UPDATE knowledge_entries SET category=:category,title=:title,
                    question=:question,answer=:answer,active=false,approved=false,
                    version=:version,updated_by=:user,updated_at=:now WHERE id=:id"""
                ),
                {
                    **payload.model_dump(),
                    "version": version,
                    "user": user["id"],
                    "now": now,
                    "id": entry_id,
                },
            )
            if row.source_unanswered_id:
                db.execute(
                    text(
                        """UPDATE unanswered_questions SET status='pending_approval',
                        answered_by=NULL,approved_answer=NULL WHERE id=:id"""
                    ),
                    {"id": row.source_unanswered_id},
                )
            db.execute(
                text(
                    """INSERT INTO knowledge_versions
                    (id,entry_id,version,category,title,question,answer,active,approved,changed_by,created_at)
                    VALUES (:version_id,:entry,:version,:category,:title,:question,:answer,
                    false,false,:user,:now)"""
                ),
                {
                    "version_id": str(uuid4()),
                    "entry": entry_id,
                    "version": version,
                    **payload.model_dump(),
                    "user": user["id"],
                    "now": now,
                },
            )
            audit(
                db, user["id"], "knowledge_updated_draft", "knowledge_entry", entry_id
            )
            db.commit()
        return {"id": entry_id, "status": "draft", "version": version}

    @app.get("/api/v1/admin/knowledge/{entry_id}/versions")
    def knowledge_versions(entry_id: str, request: Request):
        identity(request)
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT version,category,title,question,answer,active,approved,
                    changed_by,created_at FROM knowledge_versions
                    WHERE entry_id=:id ORDER BY version DESC"""
                    ),
                    {"id": entry_id},
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows]}

    @app.get("/api/v1/admin/knowledge/retrieve")
    def retrieve_knowledge(request: Request, query: str = "", limit: int = 5):
        identity(request)
        if not query.strip() or len(query) > 300:
            raise HTTPException(422, "A bounded query is required")
        limit = min(max(limit, 1), 10)
        pattern = "%" + query.replace("%", "\\%").replace("_", "\\_") + "%"
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT id,category,title,question,answer,version,updated_at
                    FROM knowledge_entries WHERE active=true AND approved=true
                    AND (title ILIKE :pattern OR question ILIKE :pattern OR answer ILIKE :pattern)
                    ORDER BY updated_at DESC LIMIT :limit"""
                    ),
                    {"pattern": pattern, "limit": limit},
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows]}

    @app.get("/api/v1/admin/unanswered")
    def unanswered(request: Request, status: str = "open"):
        identity(request)
        if status not in (
            "open",
            "pending_approval",
            "answered",
            "dismissed",
            "all",
        ):
            raise HTTPException(422, "Invalid unanswered-question status")
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT id,conversation_id,question_redacted,category,reason,
                    occurrences,status,created_at,approved_answer
                    FROM unanswered_questions WHERE (:status='all' OR status=:status)
                    ORDER BY occurrences DESC,created_at DESC LIMIT 200"""
                    ),
                    {"status": status},
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows]}

    @app.post("/api/v1/admin/unanswered/{question_id}/knowledge")
    def unanswered_to_knowledge(
        question_id: str, request: Request, payload: KnowledgeInput
    ):
        user = identity(request, admin_only=True, csrf=True)
        now, entry_id = datetime.now(timezone.utc), str(uuid4())
        with Session(engine_for(request)) as db:
            question = db.execute(
                text("SELECT question_redacted FROM unanswered_questions WHERE id=:id"),
                {"id": question_id},
            ).scalar_one_or_none()
            if question is None:
                raise HTTPException(404, "Unanswered question not found")
            db.execute(
                text(
                    """INSERT INTO knowledge_entries
                    (id,category,title,question,answer,active,approved,version,updated_by,
                    updated_at,source_unanswered_id)
                    VALUES (:id,:category,:title,:question,:answer,false,false,1,:user,:now,:source)"""
                ),
                {
                    "id": entry_id,
                    **payload.model_dump(exclude={"question"}),
                    "question": payload.question or question,
                    "user": user["id"],
                    "now": now,
                    "source": question_id,
                },
            )
            db.execute(
                text(
                    """INSERT INTO knowledge_versions
                    (id,entry_id,version,category,title,question,answer,active,approved,changed_by,created_at)
                    VALUES (:id,:entry,1,:category,:title,:question,:answer,false,false,:user,:now)"""
                ),
                {
                    "id": str(uuid4()),
                    "entry": entry_id,
                    **payload.model_dump(exclude={"question"}),
                    "question": payload.question or question,
                    "user": user["id"],
                    "now": now,
                },
            )
            db.execute(
                text(
                    """UPDATE unanswered_questions SET status='pending_approval'
                    WHERE id=:id"""
                ),
                {"id": question_id},
            )
            audit(
                db,
                user["id"],
                "unanswered_converted_to_knowledge_draft",
                "knowledge_entry",
                entry_id,
            )
            db.commit()
        return {"id": entry_id, "status": "draft", "approved": False}

    @app.get("/api/v1/admin/escalations")
    def escalations(request: Request, status: str = "open"):
        identity(request)
        if status not in ("open", "in_progress", "resolved", "closed", "all"):
            raise HTTPException(422, "Invalid escalation status")
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT id,reference,conversation_id,reason,priority,status,
                    resolution_notes,created_at,resolved_at FROM escalations
                    WHERE (:status='all' OR status=:status)
                    ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END,
                    created_at LIMIT 200"""
                    ),
                    {"status": status},
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows]}

    @app.patch("/api/v1/admin/escalations/{escalation_id}")
    def resolve_escalation(
        escalation_id: str, payload: EscalationResolution, request: Request
    ):
        user = identity(request, admin_only=True, csrf=True)
        with Session(engine_for(request)) as db:
            result = db.execute(
                text(
                    """UPDATE escalations SET status=:status,resolution_notes=:notes,
                    resolved_at=:now,resolved_by=:user WHERE id=:id"""
                ),
                {
                    "status": payload.status,
                    "notes": payload.resolution_notes,
                    "now": datetime.now(timezone.utc),
                    "user": user["id"],
                    "id": escalation_id,
                },
            )
            if not result.rowcount:
                raise HTTPException(404, "Escalation not found")
            audit(db, user["id"], "escalation_resolved", "escalation", escalation_id)
            db.commit()
        return {"id": escalation_id, "status": payload.status}

    @app.get("/api/v1/admin/settings")
    def get_settings(request: Request):
        identity(request)
        with Session(engine_for(request)) as db:
            row = (
                db.execute(
                    text(
                        "SELECT settings,updated_at FROM receptionist_settings WHERE id=1"
                    )
                )
                .mappings()
                .one_or_none()
            )
        return {"configured": bool(row), "settings": row["settings"] if row else {}}

    @app.put("/api/v1/admin/settings")
    def update_settings(payload: SettingsInput, request: Request):
        user = identity(request, admin_only=True, csrf=True)
        now = datetime.now(timezone.utc)
        with Session(engine_for(request)) as db:
            db.execute(
                text(
                    """INSERT INTO receptionist_settings (id,settings,updated_by,updated_at)
                    VALUES (1,CAST(:settings AS JSON),:user,:now)
                    ON CONFLICT (id) DO UPDATE SET settings=CAST(:settings AS JSON),
                    updated_by=:user,updated_at=:now"""
                ),
                {
                    "settings": json.dumps(payload.values),
                    "user": user["id"],
                    "now": now,
                },
            )
            audit(db, user["id"], "settings_updated", "receptionist_settings", "1")
            db.commit()
        return {"updated": True, "settings": payload.values}

    @app.get("/api/v1/admin/usage")
    def usage(request: Request):
        identity(request)
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT date_trunc('day',started_at) AS day,language,
                    COUNT(*) AS conversations,SUM(openai_input_tokens) AS input_tokens,
                    SUM(openai_output_tokens) AS output_tokens,
                    SUM(deepgram_audio_seconds) AS deepgram_audio_seconds,
                    SUM(elevenlabs_characters) AS elevenlabs_characters,
                    SUM(livekit_session_seconds) AS livekit_session_seconds,
                    SUM(estimated_cost_usd) AS estimated_cost_usd
                    FROM conversations WHERE started_at >= now()-interval '31 days'
                    GROUP BY 1,2 ORDER BY 1 DESC LIMIT 100"""
                    )
                )
                .mappings()
                .all()
            )
        return {
            "items": [dict(row) for row in rows],
            "cost_source": "provider estimates only; provider-confirmed charges unavailable",
        }

    @app.get("/api/v1/admin/audit")
    def audit_logs(request: Request, limit: int = 100):
        identity(request, admin_only=True)
        limit = min(max(limit, 1), 200)
        with Session(engine_for(request)) as db:
            rows = (
                db.execute(
                    text(
                        """SELECT l.id,l.action,l.resource_type,l.resource_id,l.created_at,
                    u.username FROM admin_audit_log l JOIN admin_users u ON u.id=l.user_id
                    ORDER BY l.created_at DESC LIMIT :limit"""
                    ),
                    {"limit": limit},
                )
                .mappings()
                .all()
            )
        return {"items": [dict(row) for row in rows]}

    @app.get("/api/v1/admin/vehicles")
    def vehicles(
        request: Request,
        query: str = "",
        year: int | None = None,
        status: str = "",
    ):
        identity(request)
        from backend.integrations.company_data import Search
        from backend.integrations.company_data.catalogue import Catalogue, VehicleQuery

        if status not in ("", "available", "unknown") or len(query) > 80:
            raise HTTPException(422, "Invalid vehicle filter")
        try:
            catalogue = Catalogue()
            if not query.strip() and year is None:
                results = catalogue.list()
            else:
                terms = " ".join(
                    part for part in (query.strip(), str(year) if year else "") if part
                )
                results = catalogue.search(
                    Search(
                        tenant="local-snapshot", query=VehicleQuery(query=terms).query
                    )
                )
        except ValidationError:
            raise HTTPException(422, "Invalid vehicle query") from None
        except CompanyError:
            raise HTTPException(503, "Vehicle snapshot is unavailable") from None
        rows = results.listings
        if status == "available":
            rows = [item for item in rows if item.status == "available"]
        elif status == "unknown":
            rows = [item for item in rows if item.status is None]
        return {
            "snapshot": True,
            "notice": "Historical snapshot; current availability is unconfirmed.",
            "items": [item.model_dump() for item in rows],
        }
