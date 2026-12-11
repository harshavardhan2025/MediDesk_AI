from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.agents.supervisor import get_runtime_chat_history, run_agent_turn
from app.database import get_db
from app.models import StaffUser
from app.schemas import TelegramSimulatorRequest
from app.security import get_current_staff
from app.ws import ws_manager

router = APIRouter(prefix="/api/telegram", tags=["Telegram Bot & Simulator"])


@router.post("/simulate")
def simulate_telegram_message(
    payload: TelegramSimulatorRequest,
    db: Session = Depends(get_db),
):
    def _notify_ws(appt):
        ws_manager.broadcast_sync(
            "appointment_created",
            {"id": appt.id, "token_number": appt.token_number, "source": "telegram"},
        )

    return run_agent_turn(
        db=db,
        telegram_id=payload.telegram_id,
        username=payload.username,
        first_name=payload.first_name,
        message=payload.message,
        on_booking_created=_notify_ws,
    )


@router.get("/conversations")
def list_conversations(
    telegram_id: str | None = Query(None),
    limit: int = 100,
    _staff: StaffUser = Depends(get_current_staff),
):
    """Returns runtime in-memory chat session logs (chats are not persisted to the database)."""
    return get_runtime_chat_history(telegram_id=telegram_id, limit=limit)
