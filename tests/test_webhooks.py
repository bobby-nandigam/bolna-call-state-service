from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.tables import call_events, calls

WEBHOOK = "/webhooks/call-status"
BASE_EVENT = {
    "event_id": "evt_1",
    "call_id": "call_1",
    "status": "completed",
    "timestamp": "2024-01-15T10:30:00Z",
    "metadata": {"duration": 20, "nested": {"connected": True}},
}


def test_event_creates_terminal_call(client: TestClient) -> None:
    response = client.post(WEBHOOK, json=BASE_EVENT)
    assert response.status_code == 200
    assert response.json() == {
        "event_id": "evt_1",
        "call_id": "call_1",
        "result": "state_updated",
    }
    state = client.get("/calls/call_1")
    assert state.status_code == 200
    assert state.json() == {
        "call_id": "call_1",
        "status": "completed",
        "last_event_id": "evt_1",
        "timestamp": "2024-01-15T10:30:00Z",
        "metadata": BASE_EVENT["metadata"],
    }


def test_duplicate_preserves_projection_and_event(
    client: TestClient, test_database: Engine
) -> None:
    assert client.post(WEBHOOK, json=BASE_EVENT).status_code == 200
    with test_database.connect() as connection:
        before = connection.execute(select(calls)).one()
        receipt = connection.execute(select(call_events)).one()

    duplicate = {
        **BASE_EVENT,
        "timestamp": "2024-01-15T16:00:00+05:30",
        "metadata": {"nested": {"connected": True}, "duration": 20},
    }
    response = client.post(WEBHOOK, json=duplicate)
    assert response.status_code == 200
    assert response.json()["result"] == "duplicate"
    with test_database.connect() as connection:
        assert connection.execute(select(calls)).one() == before
        assert connection.execute(select(call_events)).one() == receipt


@pytest.mark.parametrize(
    "change",
    [
        {"status": "failed"},
        {"call_id": "other"},
        {"timestamp": "2024-01-15T10:30:01Z"},
        {"metadata": {"duration": 20, "nested": {"connected": 1}}},
    ],
)
def test_conflicting_id_preserves_original(
    client: TestClient, test_database: Engine, change: dict[str, Any]
) -> None:
    assert client.post(WEBHOOK, json=BASE_EVENT).status_code == 200
    response = client.post(WEBHOOK, json={**BASE_EVENT, **change})
    assert response.status_code == 409
    with test_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(call_events)) == 1
        assert connection.scalar(select(calls.c.status)) == "completed"
        assert (
            connection.scalar(select(call_events.c.metadata)) == BASE_EVENT["metadata"]
        )
    assert client.get("/calls/other").status_code == 404


@pytest.mark.parametrize("missing", tuple(BASE_EVENT))
def test_required_fields(client: TestClient, missing: str) -> None:
    assert (
        client.post(
            WEBHOOK,
            json={key: value for key, value in BASE_EVENT.items() if key != missing},
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "change",
    [
        {"status": "queued"},
        {"timestamp": "now"},
        {"timestamp": "2024-01-15T10:30:00"},
        {"timestamp": "2024-01-15T10:30:00+05:99"},
        {"timestamp": 1705314600},
        {"timestamp": "0001-01-01T00:00:00+01:00"},
        {"metadata": []},
        {"metadata": None},
        {"metadata": {"private": "\x00"}},
        {"event_id": ""},
        {"event_id": "   "},
        {"call_id": "x" * 256},
        {"extra": "unexpected"},
    ],
)
def test_invalid_event_is_not_persisted(
    client: TestClient, test_database: Engine, change: dict[str, Any]
) -> None:
    response = client.post(WEBHOOK, json={**BASE_EVENT, **change})
    assert response.status_code == 422
    assert "private" not in response.text
    with test_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(call_events)) == 0
        assert connection.scalar(select(func.count()).select_from(calls)) == 0


def test_metadata_with_nonfinite_number_is_rejected(client: TestClient) -> None:
    response = client.post(
        WEBHOOK,
        content=b'{"event_id":"evt","call_id":"call","status":"failed",'
        b'"timestamp":"2024-01-15T10:30:00Z","metadata":{"private":1e999}}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert "private" not in response.text


def test_identifier_identity_survives_url_encoding(client: TestClient) -> None:
    response = client.post(WEBHOOK, json={**BASE_EVENT, "call_id": " provider/call "})
    assert response.status_code == 200
    state = client.get("/calls/%20provider%2Fcall%20")
    assert state.status_code == 200
    assert state.json()["call_id"] == " provider/call "
