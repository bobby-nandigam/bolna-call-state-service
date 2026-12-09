from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine

from app.repository import advance_state, insert_event
from app.schemas import WebhookEvent
from app.tables import call_events, calls
from tests.test_webhooks import BASE_EVENT, WEBHOOK


def submit_together(client: TestClient, events: list[dict[str, Any]]) -> list[Response]:
    barrier = Barrier(len(events), timeout=10)

    def post(event: dict[str, Any]) -> Response:
        barrier.wait()
        return client.post(WEBHOOK, json=event)

    with ThreadPoolExecutor(max_workers=len(events)) as pool:
        return list(pool.map(post, events))


def test_concurrent_duplicates(client: TestClient, test_database: Engine) -> None:
    responses = submit_together(client, [BASE_EVENT] * 8)
    assert all(response.status_code == 200 for response in responses)
    results = [response.json()["result"] for response in responses]
    assert results.count("state_updated") == 1
    assert results.count("duplicate") == 7
    with test_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(call_events)) == 1
        assert (
            connection.scalar(select(calls.c.last_event_id)) == BASE_EVENT["event_id"]
        )


def test_concurrent_distinct_events_converge(
    client: TestClient, test_database: Engine
) -> None:
    events = [
        {**BASE_EVENT, "event_id": f"evt_{index}", "status": status}
        for index, status in enumerate(
            ("completed", "ringing", "initiated", "in-progress", "failed")
        )
    ]
    assert all(
        response.status_code == 200 for response in submit_together(client, events)
    )
    with test_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(call_events)) == len(
            events
        )
        assert connection.execute(
            select(calls.c.status, calls.c.last_event_id)
        ).one() == (
            "failed",
            "evt_4",
        )


def test_concurrent_conflicting_event_ids(
    client: TestClient, test_database: Engine
) -> None:
    events = [BASE_EVENT, {**BASE_EVENT, "call_id": "call_2"}]
    responses = submit_together(client, events)
    assert sorted(response.status_code for response in responses) == [200, 409]
    accepted_call = next(
        response.json()["call_id"] for response in responses if response.is_success
    )
    with test_database.connect() as connection:
        assert connection.execute(select(calls.c.call_id)).scalar_one() == accepted_call
        assert (
            connection.execute(select(call_events.c.call_id)).scalar_one()
            == accepted_call
        )


def test_other_calls_proceed_while_first_call_is_locked(
    client: TestClient, test_database: Engine
) -> None:
    event = WebhookEvent.model_validate(BASE_EVENT)
    other = {**BASE_EVENT, "call_id": "call_2", "event_id": "evt_2"}
    with ThreadPoolExecutor(max_workers=1) as pool:
        with test_database.begin() as connection:
            assert insert_event(connection, event)
            assert advance_state(connection, event)
            future = pool.submit(client.post, WEBHOOK, json=other)
            assert future.result(timeout=5).status_code == 200
    with test_database.connect() as connection:
        assert set(connection.scalars(select(calls.c.call_id))) == {"call_1", "call_2"}


def test_failed_projection_rolls_back_event(
    client: TestClient, test_database: Engine
) -> None:
    initial = {**BASE_EVENT, "event_id": "start", "status": "initiated"}
    assert client.post(WEBHOOK, json=initial).status_code == 200
    with test_database.begin() as connection:
        connection.execute(
            text("ALTER TABLE calls ADD CHECK (last_event_id <> 'evt_1')")
        )
    response = client.post(WEBHOOK, json=BASE_EVENT)
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    with test_database.connect() as connection:
        assert (
            connection.execute(select(call_events.c.event_id)).scalar_one() == "start"
        )
        assert connection.execute(select(calls.c.last_event_id)).scalar_one() == "start"
