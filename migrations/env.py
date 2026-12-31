from alembic import context

from backend.config import settings
from backend.database import application_engine

engine = application_engine(settings())
try:
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
finally:
    engine.dispose()
