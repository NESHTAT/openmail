from alembic import context

from backend.db import engine, schema

with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=schema)
    with context.begin_transaction():
        context.run_migrations()
