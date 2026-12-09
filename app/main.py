import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import (
    DBAPIError,
    DisconnectionError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.database import database_url, make_engine
from app.domain import EventIdConflict
from app.repository import read_state
from app.schemas import CallState, WebhookEvent, WebhookResponse
from app.service import process_webhook

logger = logging.getLogger(__name__)


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


Database = Annotated[Engine, Depends(get_engine)]


def create_app(url: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
        engine = make_engine(database_url() if url is None else url)
        application.state.engine = engine
        logger.info("Call state service started")
        try:
            yield
        finally:
            engine.dispose()
            logger.info("Call state service stopped")

    application = FastAPI(title="Bolna Call State Service", lifespan=lifespan)

    @application.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        # Validation errors can contain the original input and nested metadata keys.
        known_fields = WebhookEvent.model_fields
        errors = []
        for issue in error.errors():
            location = issue["loc"]
            field = (
                [location[1]]
                if len(location) > 1 and location[1] in known_fields
                else []
            )
            errors.append(
                {
                    "loc": [location[0], *field],
                    "type": issue["type"],
                    "msg": issue["msg"],
                }
            )
        return JSONResponse(status_code=422, content={"detail": errors})

    @application.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
        unavailable = isinstance(
            error, OperationalError | PoolTimeoutError | DisconnectionError
        ) or (isinstance(error, DBAPIError) and error.connection_invalidated)
        logger.error(
            "Database operation failed (%s) method=%s",
            type(error).__name__,
            request.method,
        )
        return JSONResponse(
            status_code=503 if unavailable else 500,
            content={
                "detail": "Database unavailable"
                if unavailable
                else "Internal server error"
            },
        )

    @application.post(
        "/webhooks/call-status",
        responses={
            409: {"description": "Event ID already used with a different payload"}
        },
    )
    def receive_webhook(event: WebhookEvent, engine: Database) -> WebhookResponse:
        try:
            result = process_webhook(engine, event)
        except EventIdConflict:
            logger.warning(
                "Conflicting webhook event_id=%r call_id=%r",
                event.event_id,
                event.call_id,
            )
            raise HTTPException(
                409, "Event ID already used with a different payload"
            ) from None
        except SQLAlchemyError as error:
            logger.error(
                "Webhook processing failed event_id=%r call_id=%r error=%s",
                event.event_id,
                event.call_id,
                type(error).__name__,
            )
            raise
        logger.info(
            "Webhook %s event_id=%r call_id=%r", result, event.event_id, event.call_id
        )
        return WebhookResponse(
            event_id=event.event_id, call_id=event.call_id, result=result
        )

    @application.get(
        "/calls/{call_id:path}", responses={404: {"description": "Call not found"}}
    )
    def get_call(call_id: str, engine: Database) -> CallState:
        with engine.connect() as connection:
            state = read_state(connection, call_id)
        if state is None:
            raise HTTPException(404, "Call not found")
        return state

    @application.get(
        "/health", responses={503: {"description": "Database unavailable"}}
    )
    def health(engine: Database) -> dict[str, str]:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as error:
            logger.warning("Database readiness check failed (%s)", type(error).__name__)
            raise HTTPException(503, "Database unavailable") from None
        return {"status": "ok"}

    return application


app = create_app()
