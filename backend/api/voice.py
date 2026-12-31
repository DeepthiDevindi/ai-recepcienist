import time
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from voice_agent.config import AGENT_NAME, VoiceSettings
from voice_agent.permit import issue

ORIGIN = "http://127.0.0.1:4200"


def install(app):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[ORIGIN],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "Content-Type",
            "X-Receptionist",
            "X-Receptionist-Language",
            "X-CSRF-Token",
        ],
    )

    @app.post("/api/v1/voice/session", include_in_schema=False)
    async def create(request: Request):
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or request.headers.get("host") != "127.0.0.1:8080"
            or request.headers.get("origin") != ORIGIN
            or request.headers.get("x-receptionist") != "browser"
            or request.headers.get("x-receptionist-language", "en") not in ("en", "si")
            or request.query_params
            or await request.body()
        ):
            raise HTTPException(403, "Local browser required")
        try:
            cfg = VoiceSettings()
        except ValidationError:
            raise HTTPException(503, "Check provider configuration") from None
        if (
            not cfg.approved()
            or not cfg.enable_paid_api_tests
            or (cfg.voice_data_mode == "snapshot" and not cfg.enable_snapshot_voice)
        ):
            raise HTTPException(403, "Voice test disabled or configuration incomplete")
        language = request.headers.get("x-receptionist-language", "en")
        if language == "si" and not cfg.enable_sinhala_voice:
            raise HTTPException(403, "Sinhala voice is not enabled")
        from livekit import api

        room = "demo-" + uuid4().hex
        identity = "caller-" + uuid4().hex
        conversation_id = str(uuid4())
        engine = getattr(request.app.state, "engine", None)
        if engine is None:
            raise HTTPException(503, "Application database is unavailable")
        jwt = (
            api.AccessToken(
                cfg.livekit_api_key.get_secret_value(),
                cfg.livekit_api_secret.get_secret_value(),
            )
            .with_identity(identity)
            .with_ttl(timedelta(seconds=60))
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=room,
                    can_publish=True,
                    can_publish_sources=["microphone"],
                    can_subscribe=True,
                    can_publish_data=False,
                )
            )
            .with_room_config(
                api.RoomConfiguration(
                    agents=[
                        api.RoomAgentDispatch(
                            agent_name=AGENT_NAME,
                            metadata=f"{cfg.voice_data_mode}:{language}:{conversation_id}",
                        )
                    ]
                )
            )
            .to_jwt()
        )
        if not issue(room, identity, time.time()):
            raise HTTPException(409, "Test already issued")
        try:
            with Session(engine) as db:
                db.execute(
                    text(
                        """INSERT INTO conversations (id,started_at,language,status)
                        VALUES (:id,now(),:language,'starting')"""
                    ),
                    {"id": conversation_id, "language": language},
                )
                db.commit()
        except Exception:
            raise HTTPException(
                503, "Unable to initialize conversation record"
            ) from None
        return JSONResponse(
            {
                "url": cfg.livekit_url,
                "token": jwt,
                "mode": cfg.voice_data_mode,
                "language": language,
                "conversation_id": conversation_id,
            },
            headers={"Cache-Control": "no-store"},
        )
