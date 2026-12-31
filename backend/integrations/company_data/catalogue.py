"""Narrow, read-only projection of the reviewed local sale listings."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError, field_validator
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from backend.integrations.company_data import (
    InvalidCompanyData,
    Record,
    Search,
    SourceUnavailable,
    Unauthorized,
)


class VehicleQuery(Record):
    query: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9 ]+$")

    @field_validator("query")
    @classmethod
    def bounded(cls, value):
        words = value.upper().split()
        if not 1 <= len(words) <= 9:
            raise ValueError("Invalid vehicle reference")
        return " ".join(words)


# Only reviewed tokens may cross the API. New variants require a fresh review.
class Listing(Record):
    make: Literal["NISSAN", "HONDA", "SUZUKI", "TOYOTA"]
    model: Literal["DAYZ HIGHWAY STAR X", "WAGON R ZX", "RAIZE Z", "Z PLaYH"]
    year: Annotated[int, Field(strict=True, ge=1900, le=2100)]
    fuel_type: Literal["Hybrid"] | None
    transmission: Literal["Automatic"] | None
    engine_cc: Annotated[int, Field(strict=True, gt=0, le=20000)] | None
    color: (
        Literal["WINE RED BLACK", "PEARL WHITE", "WINE RED", "BLUE", "BLACK II"] | None
    )
    vehicle_condition: Literal["Reconditioned"] | None
    status: Literal["available"] | None

    @field_validator("status", mode="before")
    @classmethod
    def known_status(cls, value):
        return value if value == "available" else None


class Results(Record):
    listings: list[Listing] = Field(max_length=6)


def reader_engine():
    return create_engine(
        URL.create(
            "mysql+pymysql",
            username="catalog_reader",
            password=Path(".snapshot/reader").read_text(),
            host="127.0.0.1",
            port=3309,
            database="chalcepi_automobile",
        ),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 2,
            "read_timeout": 3,
            "write_timeout": 2,
            "local_infile": False,
            "init_command": "SET SESSION TRANSACTION READ ONLY",
        },
    )


# Fixed nine placeholders. Each token must match a full word in the same listing.
_FILTER = " AND ".join(
    f"(:p{i} = '' OR LOCATE(CONCAT(' ',:p{i},' '), ref)>0)" for i in range(9)
)
_QUERY = text(
    """SET STATEMENT max_statement_time=2 FOR
SELECT make,model,year,fuel_type,transmission,engine_cc,color,vehicle_condition,status
FROM (SELECT make,model,year,fuel_type,transmission,engine_cc,color,vehicle_condition,status,
UPPER(CONCAT(' ',make,' ',model,' ',year,' ')) AS ref FROM sale_vehicles) AS listings
WHERE """
    + _FILTER
    + " ORDER BY make,model,year LIMIT 6"
)


class Catalogue:
    def list(self) -> Results:
        params = {f"p{i}": "" for i in range(9)}
        try:
            with reader_engine().connect() as conn:
                records = conn.execute(_QUERY, params).mappings().all()
                return Results(listings=[Listing.model_validate(r) for r in records])
        except (OSError, SQLAlchemyError) as e:
            raise SourceUnavailable from e
        except ValidationError as e:
            raise InvalidCompanyData from e

    def search(self, request: Search) -> Results:
        if request.tenant != "local-snapshot":
            raise Unauthorized
        words = VehicleQuery(query=request.query).query.split()
        params = {f"p{i}": v for i, v in enumerate(words + [""] * (9 - len(words)))}
        try:
            with reader_engine().connect() as conn:
                records = conn.execute(_QUERY, params).mappings().all()
                return Results(listings=[Listing.model_validate(r) for r in records])
        except (OSError, SQLAlchemyError) as e:
            raise SourceUnavailable from e
        except ValidationError as e:
            raise InvalidCompanyData from e
