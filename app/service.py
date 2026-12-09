from sqlalchemy.engine import Engine

from app import repository
from app.domain import EventIdConflict, WebhookResult
from app.schemas import WebhookEvent


def process_webhook(engine: Engine, event: WebhookEvent) -> WebhookResult:
    with engine.begin() as connection:
        if repository.insert_event(connection, event):
            if repository.advance_state(connection, event):
                return WebhookResult.STATE_UPDATED
            return WebhookResult.EVENT_RECORDED

        # READ COMMITTED gives this statement a fresh snapshot after a conflicting insert.
        if not repository.matches_stored_event(connection, event):
            raise EventIdConflict
        return WebhookResult.DUPLICATE
