from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction

from app.agents.supervisor import get_runtime_chat_history, run_agent_turn
from app.database import get_db
from app.models import StaffUser
from app.schemas import TelegramSimulatorRequest
from app.security import get_current_staff
from app.telegram_bot import build_telegram_application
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


@router.post("/webhook")
async def telegram_webhook(request: Request, db: Session = Depends(get_db)):
    """Receive Telegram updates via webhook (keeps bot responsive even if Render slept)."""
    tg_app = build_telegram_application()
    if not tg_app:
        return {"ok": False, "detail": "TELEGRAM_BOT_TOKEN not configured"}

    data = await request.json()
    update = Update.de_json(data, tg_app.bot)
    if not update:
        return {"ok": True}

    user = update.effective_user
    text = None
    chat_id = None
    if update.message and update.message.text:
        text = update.message.text
        chat_id = update.message.chat_id
    elif update.callback_query and update.callback_query.data:
        text = update.callback_query.data
        chat_id = update.callback_query.message.chat_id if update.callback_query.message else None
        await tg_app.bot.answer_callback_query(update.callback_query.id)
        if chat_id and update.callback_query.message:
            try:
                await tg_app.bot.edit_message_reply_markup(
                    chat_id=chat_id,
                    message_id=update.callback_query.message.message_id,
                    reply_markup=None,
                )
            except Exception:
                pass

    if user and text and chat_id:
        try:
            await tg_app.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        except Exception:
            pass
        def _notify_ws(appt):
            ws_manager.broadcast_sync(
                "appointment_created",
                {"id": appt.id, "token_number": appt.token_number, "source": "telegram"},
            )

        res = run_agent_turn(
            db=db,
            telegram_id=str(user.id),
            username=user.username or "",
            first_name=user.first_name or "Patient",
            message=text,
            on_booking_created=_notify_ws,
        )
        buttons = res.get("metadata", {}).get("buttons") or []
        markup = (
            InlineKeyboardMarkup([[InlineKeyboardButton(b["text"], callback_data=b["callback_data"]) for b in row] for row in buttons])
            if buttons
            else None
        )
        try:
            await tg_app.bot.send_message(chat_id=chat_id, text=res["reply"], parse_mode="Markdown", reply_markup=markup)
        except Exception:
            await tg_app.bot.send_message(chat_id=chat_id, text=res["reply"], reply_markup=markup)

    return {"ok": True}
