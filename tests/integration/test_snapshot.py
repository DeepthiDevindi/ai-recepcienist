"""Opt-in local snapshot regression. No cloud requests."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from backend.config import Settings
from backend.integrations.company_data import Search
from backend.integrations.company_data.catalogue import (
    Catalogue,
    Results,
    reader_engine,
)
from backend.main import create_app
from voice_agent.validation import catalogue
from voice_agent.workflows.router import Router

pytestmark = pytest.mark.skipif(
    not Path(".snapshot/baseline.json").exists(),
    reason="Local operator restore required",
)


def test_digest_and_inventory():
    state = json.loads(Path(".snapshot/baseline.json").read_text())
    assert (
        hashlib.sha256(Path("chalcepi_automobile.sql").read_bytes()).hexdigest()
        == state["sha256"]
    )
    assert len(state["counts"]) == 30 and sum(state["counts"].values()) == 1052


def test_permissions_and_independent_projection():
    with reader_engine().connect() as c:
        assert c.scalar(text("SELECT @@tx_read_only")) == 1
        assert (
            c.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.table_privileges WHERE table_schema=DATABASE()"
                )
            )
            == 0
        )
        fields = "make model year fuel_type transmission engine_cc color vehicle_condition status".split()
        grants = set(
            c.execute(
                text(
                    "SELECT table_name,column_name,privilege_type FROM information_schema.column_privileges WHERE table_schema=DATABASE()"
                )
            )
        )
        assert grants == {("sale_vehicles", name, "SELECT") for name in fields}
        rows = (
            c.execute(
                text(
                    "SELECT make,model,year,fuel_type,transmission,engine_cc,color,vehicle_condition,status FROM sale_vehicles ORDER BY year,make"
                )
            )
            .mappings()
            .all()
        )
    assert len(rows) == 5
    for row in rows:
        result = Catalogue().search(
            Search(
                tenant="local-snapshot",
                query=f"{row['year']} {row['make']} {row['model']}",
            )
        )
        assert len(result.listings) == 1 and result.listings[0].model_dump() == dict(
            row
        )


@pytest.mark.asyncio
async def test_worker_to_real_snapshot(monkeypatch):
    app = create_app(
        Settings(voice_data_mode="snapshot", app_env="development", database_url="")
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://127.0.0.1:8080"
    ) as client:
        assert (
            await client.post("/internal/catalogue", json={"query": "Suzuki"})
        ).status_code == 403

        async def bridge(q):
            response = await client.post(
                "/internal/catalogue",
                json=q.model_dump(),
                headers={"X-worker": Path(".snapshot/bridge").read_text()},
            )
            assert response.status_code == 200
            return Results.model_validate(response.json())

        monkeypatch.setattr(catalogue, "fetch", bridge)

        def choice(ref):
            call = Obj(
                function=Obj(
                    name="receptionist",
                    arguments=json.dumps(dict(intent="availability", reference=ref)),
                )
            )
            return Obj(usage=None, choices=[Obj(message=Obj(tool_calls=[call]))])

        create = AsyncMock(side_effect=[choice("Suzuki"), choice("unknown")])
        router = Router(
            Obj(chat=Obj(completions=Obj(create=create))),
            "offline",
            pytest.fail,
            "snapshot",
        )

        async def say(s):
            return await router.respond([{"role": "user", "content": s}])

        assert "2025 or 2026" in await say("Is Suzuki available?")
        status = await say("2025")
        assert (
            "snapshot" in status
            and "lists" in status
            and "historical snapshot" in status
            and "can't confirm current availability" in status
        )
        assert await say("unknown") == catalogue.UNCONFIRMED
        assert create.await_count == 2  # Year clarification is deterministic.
        assert "ABC" not in router.greeting


@pytest.mark.asyncio
async def test_approved_questions(monkeypatch):
    # Exercise the real worker HTTP client against an in-process API and live local MariaDB.
    app = create_app(
        Settings(voice_data_mode="snapshot", app_env="development", database_url="")
    )

    def client(**kwargs):
        return AsyncClient(transport=ASGITransport(app=app), **kwargs)

    monkeypatch.setattr(catalogue.httpx, "AsyncClient", client)
    c = catalogue.VehicleConversation()
    cases = json.loads(Path("datasets/english/snapshot.json").read_text())
    for case in cases:
        if case.get("outage"):

            def offline(self, request):
                from backend.integrations.company_data import SourceUnavailable

                raise SourceUnavailable

            monkeypatch.setattr(Catalogue, "search", offline)
        action = catalogue.VehicleAction(
            intent=case["tool"], reference=case["reference"]
        )
        answer = await c.reply(action, case["question"])
        assert case["expected"] in answer
        if "as available" in answer:
            assert "can't confirm current availability" in answer
