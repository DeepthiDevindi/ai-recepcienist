"""Local PostgreSQL integration tests; creates and removes synthetic admin records."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pwdlib import PasswordHash
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.admin_records import record_metric, record_turn, redact
from backend.config import settings
from backend.database import application_engine
from backend.main import create_app
from scripts.create_admin import reset_admin_password


@pytest.mark.asyncio
async def test_admin_auth_roles_dashboard_and_knowledge(isolated_admin):
    config = settings()
    if not config.database_url.get_secret_value():
        pytest.skip("Local application PostgreSQL is not configured")
    engine = application_engine(config)
    suffix = uuid4().hex[:12]
    admin_id, operator_id = str(uuid4()), str(uuid4())
    conversation_id = str(uuid4())
    second_conversation_id = str(uuid4())
    admin_name, operator_name = "test-admin-" + suffix, "test-operator-" + suffix
    recovered_password = "recovered-test-password-2026"
    app = create_app(config)
    with Session(engine) as db:
        previous_settings = (
            db.execute(
                text(
                    "SELECT settings,updated_by,updated_at FROM receptionist_settings WHERE id=1"
                )
            )
            .mappings()
            .one_or_none()
        )
    try:
        with Session(engine) as db:
            for user_id, username, role in (
                (admin_id, admin_name, "admin"),
                (operator_id, operator_name, "operator"),
            ):
                db.execute(
                    text(
                        """INSERT INTO admin_users
                        (id,username,password_hash,role,active,created_at)
                        VALUES (:id,:name,:hash,:role,true,now())"""
                    ),
                    {
                        "id": user_id,
                        "name": username,
                        "hash": PasswordHash.recommended().hash(
                            "test-only-password-123"
                        ),
                        "role": role,
                    },
                )
            db.execute(
                text(
                    """INSERT INTO conversations (id,started_at,language,status)
                    VALUES (:id,:now,'en','starting')"""
                ),
                {"id": conversation_id, "now": datetime.now(timezone.utc)},
            )
            db.execute(
                text(
                    """INSERT INTO conversations (id,started_at,language,status)
                    VALUES (:id,:now,'en','starting')"""
                ),
                {"id": second_conversation_id, "now": datetime.now(timezone.utc)},
            )
            db.execute(
                text(
                    """INSERT INTO admin_sessions
                    (id,user_id,token_hash,csrf_token,expires_at,created_at)
                    VALUES (:id,:user,:token,:csrf,:expires,:created)"""
                ),
                {
                    "id": str(uuid4()),
                    "user": admin_id,
                    "token": "a" * 64,
                    "csrf": "test-csrf-token",
                    "expires": datetime.now(timezone.utc) + timedelta(hours=8),
                    "created": datetime.now(timezone.utc),
                },
            )
            assert reset_admin_password(db, admin_name, recovered_password) == admin_id
            assert (
                db.scalar(
                    text("SELECT count(*) FROM admin_sessions WHERE user_id=:id"),
                    {"id": admin_id},
                )
                == 0
            )
            saved_hash = db.scalar(
                text("SELECT password_hash FROM admin_users WHERE id=:id"),
                {"id": admin_id},
            )
            assert PasswordHash.recommended().verify(recovered_password, saved_hash)
            db.commit()
        record_turn(
            conversation_id,
            "Is it available? Call +94 77 123 4567",
            "I can't confirm current availability.",
            "availability",
            85,
            31,
            12,
            False,
            lookup_result=True,
            unanswered_reason="current_availability_not_verified",
            escalation_reason="current_availability",
            evidence_ids=["approved-snapshot-reference"],
        )
        record_turn(
            second_conversation_id,
            "Is it available? Call +94 77 123 4567",
            "I can't confirm current availability.",
            "availability",
            85,
            31,
            12,
            False,
            lookup_result=True,
            unanswered_reason="current_availability_not_verified",
            escalation_reason="current_availability",
        )
        record_metric(conversation_id, "end_of_speech_to_response", 412.5)
        with Session(engine) as db:
            isolated_unanswered = db.execute(
                text(
                    """SELECT conversation_id,occurrences FROM unanswered_questions
                    WHERE question_hash=:hash AND conversation_id IN (:first,:second)"""
                ),
                {
                    "hash": hashlib.sha256(
                        redact("Is it available? Call +94 77 123 4567")
                        .casefold()
                        .encode()
                    ).hexdigest(),
                    "first": conversation_id,
                    "second": second_conversation_id,
                },
            ).all()
            assert {row.conversation_id for row in isolated_unanswered} == {
                conversation_id,
                second_conversation_id,
            }
            assert all(row.occurrences == 1 for row in isolated_unanswered)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://127.0.0.1:8080"
            ) as client:
                assert (await client.get("/api/v1/admin/dashboard")).status_code == 401
                admin = await client.post(
                    "/api/v1/admin/auth/login",
                    json={"username": admin_name, "password": recovered_password},
                )
                assert admin.status_code == 200
                csrf = admin.json()["csrf_token"]
                headers = {"X-CSRF-Token": csrf}
                overview = await client.get("/api/v1/admin/dashboard")
                assert overview.status_code == 200
                assert overview.json()["totals"]["conversations"] == 2
                history = await client.get(
                    "/api/v1/admin/conversations",
                    params={"query": conversation_id},
                )
                assert history.status_code == 200
                assert history.json()["items"][0]["question_count"] == 1
                detail = await client.get(
                    f"/api/v1/admin/conversations/{conversation_id}"
                )
                assert "+94 77 123 4567" not in detail.text
                assert detail.json()["turns"][0]["unanswered_reason"]
                assert detail.json()["turns"][0]["evidence_ids"] == [
                    "approved-snapshot-reference"
                ]
                assert detail.json()["metrics"][0]["kind"] == (
                    "end_of_speech_to_response"
                )
                assert float(detail.json()["metrics"][0]["value_ms"]) == 412.5
                unanswered_queue = await client.get("/api/v1/admin/unanswered")
                assert any(
                    row["conversation_id"] == conversation_id
                    for row in unanswered_queue.json()["items"]
                )
                unanswered = next(
                    row
                    for row in unanswered_queue.json()["items"]
                    if row["conversation_id"] == conversation_id
                )
                answer_draft = await client.post(
                    f"/api/v1/admin/unanswered/{unanswered['id']}/knowledge",
                    json={
                        "category": "vehicle_information",
                        "title": "Human reviewed answer " + suffix,
                        "question": unanswered["question_redacted"],
                        "answer": "This administrator-provided answer is a draft.",
                    },
                    headers=headers,
                )
                assert answer_draft.status_code == 200
                assert answer_draft.json()["approved"] is False
                pending = (
                    await client.get(
                        "/api/v1/admin/unanswered",
                        params={"status": "pending_approval"},
                    )
                ).json()["items"]
                assert (
                    next(
                        row
                        for row in pending
                        if row["conversation_id"] == conversation_id
                    )["status"]
                    == "pending_approval"
                )
                assert (
                    await client.post(
                        f"/api/v1/admin/knowledge/{answer_draft.json()['id']}/approve",
                        headers=headers,
                    )
                ).status_code == 200
                answered = (
                    await client.get(
                        "/api/v1/admin/unanswered",
                        params={"status": "answered"},
                    )
                ).json()["items"]
                assert (
                    next(
                        row
                        for row in answered
                        if row["conversation_id"] == conversation_id
                    )["status"]
                    == "answered"
                )
                assert (
                    await client.put(
                        f"/api/v1/admin/knowledge/{answer_draft.json()['id']}",
                        json={
                            "category": "test",
                            "title": "Synthetic approved test " + suffix,
                            "question": "Can this test knowledge be retrieved?",
                            "answer": "Revised synthetic test answer.",
                        },
                        headers=headers,
                    )
                ).status_code == 200
                pending = (
                    await client.get(
                        "/api/v1/admin/unanswered",
                        params={"status": "pending_approval"},
                    )
                ).json()["items"]
                assert (
                    next(
                        row
                        for row in pending
                        if row["conversation_id"] == conversation_id
                    )["status"]
                    == "pending_approval"
                )
                queue = await client.get("/api/v1/admin/escalations")
                escalation = next(
                    row
                    for row in queue.json()["items"]
                    if row["conversation_id"] == conversation_id
                )
                resolved = await client.patch(
                    f"/api/v1/admin/escalations/{escalation['id']}",
                    json={
                        "status": "resolved",
                        "resolution_notes": "Synthetic integration test resolution",
                    },
                    headers=headers,
                )
                assert resolved.status_code == 200

                payload = {
                    "category": "test",
                    "title": "Synthetic approved test " + suffix,
                    "question": "Can this test knowledge be retrieved?",
                    "answer": "This answer is synthetic test content.",
                }
                draft = await client.post(
                    "/api/v1/admin/knowledge", json=payload, headers=headers
                )
                assert draft.status_code == 200 and draft.json()["status"] == "draft"
                entry_id = draft.json()["id"]
                query = payload["title"]
                before = await client.get(
                    "/api/v1/admin/knowledge/retrieve", params={"query": query}
                )
                assert entry_id not in {row["id"] for row in before.json()["items"]}
                bridge_headers = {
                    "X-Worker": Path(".snapshot/bridge").read_text().strip()
                }
                internal_before = await client.post(
                    "/internal/approved-knowledge",
                    json={"query": query},
                    headers=bridge_headers,
                )
                assert internal_before.status_code == 200
                assert internal_before.json()["items"] == []
                inactive = await client.post(
                    f"/api/v1/admin/knowledge/{entry_id}/approve",
                    headers=headers,
                    params={"active": "false"},
                )
                assert inactive.status_code == 200
                internal_inactive = await client.post(
                    "/internal/approved-knowledge",
                    json={"query": query},
                    headers=bridge_headers,
                )
                assert internal_inactive.json()["items"] == []
                approved = await client.post(
                    f"/api/v1/admin/knowledge/{entry_id}/approve", headers=headers
                )
                assert approved.status_code == 200
                internal_after = await client.post(
                    "/internal/approved-knowledge",
                    json={"query": query},
                    headers=bridge_headers,
                )
                assert internal_after.status_code == 200
                assert internal_after.json()["items"][0]["id"] == entry_id
                assert internal_after.json()["items"][0]["approved"] is True
                assert internal_after.json()["items"][0]["active"] is True
                after = await client.get(
                    "/api/v1/admin/knowledge/retrieve", params={"query": query}
                )
                assert entry_id in {row["id"] for row in after.json()["items"]}
                versions = await client.get(
                    f"/api/v1/admin/knowledge/{entry_id}/versions"
                )
                assert versions.status_code == 200
                assert versions.json()["items"][0]["approved"] is True

                updated = await client.put(
                    f"/api/v1/admin/knowledge/{entry_id}",
                    json={**payload, "answer": "Revised administrator draft."},
                    headers=headers,
                )
                assert updated.status_code == 200 and updated.json()["version"] == 2
                stale = await client.post(
                    f"/api/v1/admin/knowledge/{entry_id}/approve?version=1",
                    headers=headers,
                )
                assert stale.status_code == 409
                assert (
                    await client.post(
                        f"/api/v1/admin/knowledge/{entry_id}/approve",
                        headers=headers,
                    )
                ).status_code == 200
                settings_update = await client.put(
                    "/api/v1/admin/settings",
                    json={
                        "values": {
                            "english_greeting": "Administrator approved greeting",
                            "default_language": "en",
                        }
                    },
                    headers=headers,
                )
                assert settings_update.status_code == 200
                assert (await client.get("/api/v1/admin/settings")).json()["settings"][
                    "english_greeting"
                ] == "Administrator approved greeting"
                forbidden_settings = await client.put(
                    "/api/v1/admin/settings",
                    json={"values": {"nested": {"api_key": "do-not-store"}}},
                    headers=headers,
                )
                assert forbidden_settings.status_code == 422
                audit = await client.get("/api/v1/admin/audit")
                assert any(
                    row["action"] == "knowledge_approved"
                    for row in audit.json()["items"]
                )
                vehicles = await client.get("/api/v1/admin/vehicles")
                if Path(".snapshot/baseline.json").exists():
                    from backend.integrations.company_data.catalogue import Catalogue

                    assert vehicles.status_code == 200
                    assert (
                        vehicles.json()["items"]
                        == Catalogue().list().model_dump()["listings"]
                    )
                    assert all("price" not in v for v in vehicles.json()["items"])
                    filtered = await client.get(
                        "/api/v1/admin/vehicles",
                        params={"query": "Toyota", "year": 2026},
                    )
                    assert len(filtered.json()["items"]) == 1
                else:
                    assert vehicles.status_code == 503
                assert (await client.get("/api/v1/admin/usage")).status_code == 200
                assert (
                    await client.get(f"/api/v1/admin/conversations/{conversation_id}")
                ).json()["metrics"][0]["kind"] == ("end_of_speech_to_response")

                operator = await client.post(
                    "/api/v1/admin/auth/logout", headers=headers
                )
                assert operator.status_code == 200
                login = await client.post(
                    "/api/v1/admin/auth/login",
                    json={
                        "username": operator_name,
                        "password": "test-only-password-123",
                    },
                )
                assert login.status_code == 200
                operator_headers = {"X-CSRF-Token": login.json()["csrf_token"]}
                denied = await client.post(
                    "/api/v1/admin/knowledge",
                    json={**payload, "title": "operator prohibited"},
                    headers=operator_headers,
                )
                assert denied.status_code == 403
                assert (
                    await client.put(
                        "/api/v1/admin/settings",
                        json={"values": {"company_name": "not approved"}},
                        headers=operator_headers,
                    )
                ).status_code == 403
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://127.0.0.1:8080"
            ) as client:
                await client.post(
                    "/api/v1/admin/auth/login",
                    json={
                        "username": admin_name,
                        "password": recovered_password,
                    },
                )
                persisted = await client.get("/api/v1/admin/settings")
                assert persisted.status_code == 200
                assert (
                    persisted.json()["settings"]["english_greeting"]
                    == "Administrator approved greeting"
                )
    finally:
        with Session(engine) as db:
            if previous_settings is None:
                db.execute(
                    text(
                        """DELETE FROM receptionist_settings WHERE id=1
                        AND updated_by=:admin"""
                    ),
                    {"admin": admin_id},
                )
            else:
                db.execute(
                    text(
                        """UPDATE receptionist_settings SET settings=CAST(:settings AS JSON),
                        updated_by=:updated_by,updated_at=:updated_at WHERE id=1"""
                    ),
                    {
                        "settings": json.dumps(previous_settings["settings"]),
                        "updated_by": previous_settings["updated_by"],
                        "updated_at": previous_settings["updated_at"],
                    },
                )
            db.execute(
                text("DELETE FROM admin_audit_log WHERE user_id IN (:admin,:operator)"),
                {"admin": admin_id, "operator": operator_id},
            )
            db.execute(
                text("DELETE FROM admin_sessions WHERE user_id IN (:admin,:operator)"),
                {"admin": admin_id, "operator": operator_id},
            )
            db.execute(
                text(
                    """DELETE FROM knowledge_entries
                    WHERE source_unanswered_id IN (
                        SELECT id FROM unanswered_questions WHERE conversation_id=:id
                    )"""
                ),
                {"id": conversation_id},
            )
            db.execute(
                text(
                    "DELETE FROM unanswered_questions WHERE conversation_id IN (:id,:second)"
                ),
                {"id": conversation_id, "second": second_conversation_id},
            )
            db.execute(
                text("DELETE FROM escalations WHERE conversation_id IN (:id,:second)"),
                {"id": conversation_id, "second": second_conversation_id},
            )
            db.execute(
                text("DELETE FROM conversations WHERE id IN (:id,:second)"),
                {"id": conversation_id, "second": second_conversation_id},
            )
            db.execute(
                text("DELETE FROM knowledge_entries WHERE updated_by=:admin"),
                {"admin": admin_id},
            )
            db.execute(
                text("DELETE FROM admin_users WHERE id IN (:admin,:operator)"),
                {"admin": admin_id, "operator": operator_id},
            )
            db.commit()
        engine.dispose()
