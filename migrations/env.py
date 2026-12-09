from alembic import context

from app.database import database_url, make_engine
from app.tables import schema


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(
            url=database_url(), target_metadata=schema, literal_binds=True
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    supplied_connection = context.config.attributes.get("connection")
    if supplied_connection is not None:
        context.configure(connection=supplied_connection, target_metadata=schema)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = make_engine(database_url())
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=schema)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
