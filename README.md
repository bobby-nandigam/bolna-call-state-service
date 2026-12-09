# Bolna Call State Service

## Project overview

A local FastAPI service that records telephony status webhooks and provides the current state of a call. It runs on Python 3.12 and PostgreSQL 16. Bolna and telephony provider integrations are outside the assignment scope.

## Quick start

Run this command from the repository root.

```sh
docker compose up --build
```

Compose waits for PostgreSQL, runs Alembic migrations, and starts the application on loopback port 8000. PostgreSQL data persists in the Compose volume. The Compose credentials are local defaults. A process running outside Compose reads its SQLAlchemy PostgreSQL connection URL from `DATABASE_URL`.

## API usage

| Endpoint | Responses |
| --- | --- |
| `POST /webhooks/call-status` | 200 for accepted events and identical retries, 409 for conflicting event IDs, 422 for invalid requests |
| `GET /calls/{call_id}` | 200 with the winning event's state, 404 for an unknown call |
| `GET /health` | 200 when PostgreSQL answers, 503 when it cannot be reached |

The API returns 503 for temporary database unavailability and 500 for unexpected persistence errors. Swagger is at `http://localhost:8000/docs`, and the OpenAPI schema is at `/openapi.json`.

Send a terminal event, deliver an earlier event late, then retry the terminal event. These commands create fresh IDs on each run.

```sh
base=http://localhost:8000
call_id="call_$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
completed="{\"event_id\":\"${call_id}_end\",\"call_id\":\"$call_id\",\"status\":\"completed\",\"timestamp\":\"2024-01-15T10:30:00Z\",\"metadata\":{}}"

curl -fsS "$base/webhooks/call-status" -H 'Content-Type: application/json' -d "$completed"
curl -fsS "$base/webhooks/call-status" -H 'Content-Type: application/json' \
  -d "{\"event_id\":\"${call_id}_progress\",\"call_id\":\"$call_id\",\"status\":\"in-progress\",\"timestamp\":\"2024-01-15T10:29:00Z\",\"metadata\":{}}"
curl -fsS "$base/webhooks/call-status" -H 'Content-Type: application/json' -d "$completed"
curl -fsS "$base/calls/$call_id"
```

The webhook results are `state_updated`, `event_recorded`, and `duplicate`. The GET returns `completed`. URL-encode special characters in call IDs when querying. Run `python3 scripts/simulate_webhooks.py` for normal, delayed, repeated, and concurrent deliveries.

## Architecture and data model

PostgreSQL is the source of truth. `call_events` is the service's append-only log, keyed by event ID and indexed by call ID. It stores provider event time separately from database receipt time. `calls` is keyed by call ID and stores the winning state and metadata, with a foreign key to the event and a check tying status to rank.

A single event table with a matching ordering index and a top-one query would also be a valid, simpler design. The projection adds a conditional write so each lookup reads one row directly by primary key and the lifecycle decision is made at ingestion. The log retains the full history, including stale events.

## Duplicate handling

Event IDs and call IDs are globally unique within this service's scope. Insert the event with `ON CONFLICT DO NOTHING RETURNING`. On conflict, compare call ID, status, normalized timestamp, and metadata using JSONB equality, which ignores object key order. An identical retry leaves both tables unchanged. Reusing an event ID with a different payload returns 409 and preserves the original event and projection.

## Out-of-order event handling

The greatest tuple `(status_rank, event_timestamp, event_id)` wins. Ranks increase from initiated to ringing to in-progress. Completed and failed share the highest rank. A newer timestamp wins a tie in rank, including between completed and failed. If timestamps also match, the greater event ID under PostgreSQL's `C` collation wins. Event ID ordering is arbitrary and carries no time information. Receipt time never enters the comparison.

## Concurrency and transaction guarantees

One READ COMMITTED transaction covers event insertion and the conditional projection upsert. The unique event ID index coordinates concurrent deliveries, and the subsequent duplicate lookup gets a fresh statement snapshot. Conflicting projection writes serialize on the call row. PostgreSQL checks the ordering predicate against the row it can update, so a stale transaction cannot overwrite a winner. Different calls with distinct event IDs do not contend for the same rows. A projection failure rolls back the insert, and the HTTP success response follows commit. This is idempotent processing under repeated delivery. A response can still be lost after commit.

## Assumptions and trade-offs

Monotonic lifecycle precedence is an assignment policy. Calls cannot reopen under the same ID, provider clock skew can affect equal-rank events, and real provider lifecycle semantics may differ. Timestamps require an ISO 8601 date-time with an explicit offset and are normalized to UTC at microsecond precision. Metadata must be a JSON object with finite numbers. Python's normal JSON number precision applies. Unknown top-level fields are rejected. IDs must contain a non-whitespace character and fit within 255 characters. Their original text is preserved.

## Running tests

```sh
docker compose run --build --rm tests
```

Tests use real PostgreSQL. Each test creates and migrates a private randomly named schema and drops only that schema afterward. The test runner can also use a local PostgreSQL instance by setting `TEST_DATABASE_URL` to a SQLAlchemy PostgreSQL URL whose role can create schemas. Install Python 3.12 and uv before running the following commands.

```sh
uv sync --locked
uv run --locked python -m pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

## Known limitations and future improvements

Use this service for local evaluation. Public exposure requires webhook authentication and additional security controls, including request size and rate limits. The first improvement would be provider-specific signature verification and provider-scoped call and event IDs. Event retention and lifecycle corrections would require explicit policies.
