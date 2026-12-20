import asyncio
import logging
import threading
from collections import deque

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.error import BadRequest

from app.agents.supervisor import get_runtime_chat_history, run_agent_turn
from app.config import get_settings
from app.database import SessionLocal, get_db
from app.models import StaffUser
from app.schemas import TelegramSimulatorRequest
from app.security import get_current_staff
from app.ws import ws_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/telegram", tags=["Telegram Bot & Simulator"])

_SEEN_UPDATE_LOCK = threading.Lock()
_SEEN_UPDATE_IDS: set[int] = set()
_SEEN_UPDATE_ORDER: deque[int] = deque()
_MAX_SEEN_UPDATES = 500


def _mark_update_seen(update_id: int | None) -> bool:
    """Return True if this update_id is new; False if already processed."""
    if update_id is None:
        return True
    with _SEEN_UPDATE_LOCK:
        if update_id in _SEEN_UPDATE_IDS:
            return False
        _SEEN_UPDATE_IDS.add(update_id)
        _SEEN_UPDATE_ORDER.append(update_id)
        while len(_SEEN_UPDATE_ORDER) > _MAX_SEEN_UPDATES:
            old = _SEEN_UPDATE_ORDER.popleft()
            _SEEN_UPDATE_IDS.discard(old)
        return True


def _run_turn_in_fresh_session(telegram_id: str, username: str, first_name: str, message: str) -> dict:
    db = SessionLocal()
    try:
        def _notify_ws(appt):
            ws_manager.broadcast_sync(
                "appointment_created",
                {"id": appt.id, "token_number": appt.token_number, "source": "telegram"},
            )

        return run_agent_turn(
            db=db,
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            message=message,
            on_booking_created=_notify_ws,
        )
    finally:
        db.close()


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
async def telegram_webhook(request: Request):
    """Receive Telegram updates via webhook without blocking the FastAPI event loop."""
    settings = get_settings()
    if not settings.TELEGRAM_BOT_TOKEN:
        return {"ok": False, "detail": "TELEGRAM_BOT_TOKEN not configured"}

    if settings.TELEGRAM_WEBHOOK_SECRET:
        header_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if header_secret != settings.TELEGRAM_WEBHOOK_SECRET:
            raise HTTPException(status_code=403, detail="Invalid webhook secret")

    data = await request.json()
    async with Bot(token=settings.TELEGRAM_BOT_TOKEN) as bot:
        update = Update.de_json(data, bot)
        if not update:
            return {"ok": True}
        if not _mark_update_seen(update.update_id):
            return {"ok": True, "duplicate": True}

        user = update.effective_user
        text = None
        chat_id = None
        if update.message and update.message.text:
            text = update.message.text
            chat_id = update.message.chat_id
        elif update.callback_query and update.callback_query.data:
            text = update.callback_query.data
            chat_id = update.callback_query.message.chat_id if update.callback_query.message else None
            try:
                await bot.answer_callback_query(update.callback_query.id)
            except Exception:
                pass
            if chat_id and update.callback_query.message:
                try:
                    await bot.edit_message_reply_markup(
                        chat_id=chat_id,
                        message_id=update.callback_query.message.message_id,
                        reply_markup=None,
                    )
                except Exception:
                    pass

        if user and text and chat_id:
            try:
                await bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
            except Exception:
                pass

            res = await asyncio.to_thread(
                _run_turn_in_fresh_session,
                str(user.id),
                user.username or "",
                user.first_name or "Patient",
                text,
            )
            buttons = res.get("metadata", {}).get("buttons") or []
            markup = (
                InlineKeyboardMarkup(
                    [[InlineKeyboardButton(b["text"], callback_data=b["callback_data"]) for b in row] for row in buttons]
                )
                if buttons
                else None
            )
            try:
                await bot.send_message(chat_id=chat_id, text=res["reply"], parse_mode="Markdown", reply_markup=markup)
            except BadRequest:
                await bot.send_message(chat_id=chat_id, text=res["reply"], reply_markup=markup)
            except Exception:
                logger.exception("Failed to send Telegram webhook reply")

    return {"ok": True}
