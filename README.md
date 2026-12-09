# Bolna Call State Service

## Project overview

A Python 3.12 service that accepts telephony webhooks and exposes the current state of each call. It uses FastAPI and PostgreSQL 16. Bolna and provider integrations are outside the assignment scope.

## Quick start

Run `docker compose up --build` from the repository root. Compose waits for PostgreSQL, applies Alembic migrations, and serves the API on port 8000. Swagger is at [localhost:8000/docs](http://localhost:8000/docs). Outside Compose, set `DATABASE_URL` to a SQLAlchemy PostgreSQL URL.

## API usage

| Endpoint | Response |
| --- | --- |
| `POST /webhooks/call-status` | 200 on acceptance or retry, 409 on event ID reuse with different content, 422 on invalid input |
| `GET /calls/{call_id}` | Current state, or 404 |
| `GET /health` | 200 if PostgreSQL responds, otherwise 503 |

Database unavailability returns 503. Unexpected persistence errors return 500.

```sh
base=http://localhost:8000
id="call_$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"

send() {
  curl -fsS "$base/webhooks/call-status" -H 'Content-Type: application/json' \
    -d "{\"event_id\":\"${id}_$1\",\"call_id\":\"$id\",\"status\":\"$2\",\"timestamp\":\"2024-01-15T$3:00Z\",\"metadata\":{}}"
  printf '\n'
}

send end completed 10:30
send progress in-progress 10:29
send end completed 10:30
curl -fsS "$base/calls/$id"
```

The POSTs return `state_updated`, `event_recorded`, and `duplicate`. The call stays `completed`. Run `python3 scripts/simulate_webhooks.py` to also try concurrent delivery.

## Architecture and data model

PostgreSQL is the source of truth. `call_events` keeps every accepted event, including stale ones. `calls` references the winning event and supports a primary-key lookup. An indexed query against the event log alone would be simpler. The projection adds a conditional write to make reads predictable and resolve precedence at ingestion.

## Duplicate handling

Event and call IDs are globally unique within this service. `ON CONFLICT DO NOTHING RETURNING` detects a reused event ID. Identical call ID, status, UTC timestamp, and JSONB metadata yield a successful retry without changing either table. A different payload returns 409 and preserves the original event.

## Out-of-order event handling

The greatest `(status_rank, event_timestamp, event_id)` wins. Rank increases from initiated to ringing to in-progress, then completed and failed share the highest rank. Conflicting terminal events resolve by timestamp, then by event ID using PostgreSQL's `C` collation. ID ordering is arbitrary. Receipt time is stored separately and plays no role.

## Concurrency and transaction guarantees

One READ COMMITTED transaction covers the insert and conditional upsert. The unique event index coordinates retries. The projection upsert compares precedence against the current row after competing writes, so late events cannot regress state. Different calls with distinct event IDs do not contend for the same rows. A projection failure rolls back the insert. Success follows commit, and a retry after a lost response is safe.

## Assumptions and trade-offs

Lifecycle precedence is an assignment policy. Calls cannot reopen under the same ID. Provider clock skew can affect equal-rank events. Timestamps require an ISO 8601 date-time with an explicit offset and are stored at microsecond precision. Metadata must be a JSON object with finite numbers. Unknown fields are rejected. IDs keep their exact text and must contain a non-whitespace character within 255 characters.

## Running tests

Run `docker compose run --build --rm tests`. Each test migrates and drops its own PostgreSQL schema. For a local run, set `TEST_DATABASE_URL` to a PostgreSQL URL with schema creation privileges, then run `uv sync --locked` and `uv run --locked python -m pytest`.

## Known limitations and future improvements

The service is for local evaluation. Public exposure requires webhook authentication and controls such as request size and rate limits. The first improvement would be provider-specific signature verification and provider-scoped call and event IDs.
