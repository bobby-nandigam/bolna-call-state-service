import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine, make_url

from app.database import make_engine
from app.main import create_app


@pytest.fixture
def test_database() -> Iterator[Engine]:
    base_url = make_url(os.environ["TEST_DATABASE_URL"])
    admin = make_engine(base_url.render_as_string(hide_password=False))
    schema = f"test_{uuid4().hex}"
    try:
        with admin.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {schema}"))
        url = base_url.update_query_dict({"options": f"-csearch_path={schema}"})
        engine = make_engine(url.render_as_string(hide_password=False))
        try:
            config = Config("alembic.ini")
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            yield engine
        finally:
            engine.dispose()
            with admin.begin() as connection:
                connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    finally:
        admin.dispose()


@pytest.fixture
def client(test_database: Engine) -> Iterator[TestClient]:
    with TestClient(
        create_app(test_database.url.render_as_string(hide_password=False))
    ) as client:
        yield client
