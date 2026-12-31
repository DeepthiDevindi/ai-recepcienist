import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from backend.config import settings
from backend.main import create_app
from tests import api_client


@pytest.mark.asyncio
async def test_migrated_database():
    config = Config("alembic.ini")
    assert config.get_main_option("sqlalchemy.url") is None
    app = create_app(settings())
    async with api_client(app) as client:
        assert (await client.get("/ready")).status_code == 200
        with app.state.engine.connect() as conn:
            assert conn.scalar(text("select current_database()")) == "receptionist"
            assert (
                conn.scalar(text("select version_num from alembic_version"))
                == ScriptDirectory.from_config(config).get_current_head()
            )
            assert conn.scalar(text("select vector_dims('[1,2]'::vector)")) == 2
