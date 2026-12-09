from itertools import permutations
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.main import create_app
from app.tables import call_events
from tests.test_webhooks import BASE_EVENT, WEBHOOK


def test_normal_lifecycle(client: TestClient) -> None:
    for index, status in enumerate(
        ("initiated", "ringing", "in-progress", "completed")
    ):
        response = client.post(
            WEBHOOK, json={**BASE_EVENT, "event_id": f"evt_{index}", "status": status}
        )
        assert response.json()["result"] == "state_updated"
        assert client.get("/calls/call_1").json()["status"] == status


@pytest.mark.parametrize(
    "terminal, earlier", [("completed", "in-progress"), ("failed", "initiated")]
)
def test_delayed_lower_rank_is_recorded(
    client: TestClient, test_database: Engine, terminal: str, earlier: str
) -> None:
    assert (
        client.post(WEBHOOK, json={**BASE_EVENT, "status": terminal}).status_code == 200
    )
    stale = {**BASE_EVENT, "event_id": "evt_stale", "status": earlier}
    stale["timestamp"] = "2024-01-15T10:40:00Z"
    assert client.post(WEBHOOK, json=stale).json()["result"] == "event_recorded"
    assert client.get("/calls/call_1").json()["status"] == terminal
    with test_database.connect() as connection:
        statement = select(call_events.c.status).where(
            call_events.c.event_id == "evt_stale"
        )
        assert connection.scalar(statement) == earlier


def test_all_permutations_choose_same_winner(client: TestClient) -> None:
    events = [
        ("z", "ringing", "2024-01-15T11:00:00Z"),
        ("y", "completed", "2024-01-15T10:30:00Z"),
        ("Z", "completed", "2024-01-15T10:31:00Z"),
        ("a", "failed", "2024-01-15T10:31:00Z"),
    ]
    for index, ordering in enumerate(permutations(events)):
        call_id = f"call_{index}"
        for suffix, status, timestamp in ordering:
            response = client.post(
                WEBHOOK,
                json={
                    **BASE_EVENT,
                    "call_id": call_id,
                    "event_id": f"{call_id}_{suffix}",
                    "status": status,
                    "timestamp": timestamp,
                },
            )
            assert response.status_code == 200
        state = client.get(f"/calls/{call_id}").json()
        assert state["status"] == "failed"
        assert state["last_event_id"] == f"{call_id}_a"


def test_unknown_call_and_ready_database(client: TestClient) -> None:
    assert client.get("/calls/unknown").status_code == 404
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unavailable_database_is_sanitized(test_database: Engine) -> None:
    nonexistent_database = f"missing_{uuid4().hex}"
    url = test_database.url.set(database=nonexistent_database)
    with TestClient(create_app(url.render_as_string(hide_password=False))) as client:
        for response in (client.get("/health"), client.post(WEBHOOK, json=BASE_EVENT)):
            assert response.status_code == 503
            assert response.json() == {"detail": "Database unavailable"}
