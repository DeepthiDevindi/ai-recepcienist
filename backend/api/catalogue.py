"""Private development worker boundary. No browser access."""

from pathlib import Path
from secrets import compare_digest

from fastapi import HTTPException, Request

from backend.integrations.company_data import CompanyError, Search
from backend.integrations.company_data.catalogue import Catalogue, Results, VehicleQuery


def install(app):
    @app.post("/internal/catalogue", include_in_schema=False)
    def search(query: VehicleQuery, request: Request) -> Results:
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or "origin" in request.headers
        ):
            raise HTTPException(403)
        try:
            key = Path(".snapshot/bridge").read_bytes()
            if len(key) != 64 or not compare_digest(
                key, request.headers.get("x-worker", "").encode()
            ):
                raise HTTPException(403)
            return Catalogue().search(
                Search(tenant="local-snapshot", query=query.query)
            )
        except (CompanyError, OSError):
            raise HTTPException(503, "Catalogue unavailable") from None
