from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.config import Settings


def application_engine(config: Settings) -> Engine:
    url = config.database_url.get_secret_value()
    if not url or url == config.company_database_url.get_secret_value():
        raise ValueError("A dedicated application database is required")
    return create_engine(
        url,
        hide_parameters=True,
        pool_timeout=2,
        connect_args={"connect_timeout": 2, "options": "-c statement_timeout=3000"},
    )


def ready(engine: Engine) -> bool:
    with Session(engine) as session:
        return bool(
            session.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector')"
                )
            )
        )
