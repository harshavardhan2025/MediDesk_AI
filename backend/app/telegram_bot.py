import logging
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from app.agents.supervisor import run_agent_turn
from app.config import get_settings
from app.database import SessionLocal
from app.ws import ws_manager

logger = logging.getLogger(__name__)


def _build_keyboard(metadata: dict | None) -> InlineKeyboardMarkup | None:
    rows = (metadata or {}).get("buttons") or []
    if not rows:
        return None
    keyboard = [
        [InlineKeyboardButton(btn["text"], callback_data=btn["callback_data"][:64]) for btn in row]
        for row in rows
        if row
    ]
    return InlineKeyboardMarkup(keyboard) if keyboard else None


def _run_turn_for_telegram(user, text: str) -> dict:
    db = SessionLocal()
    try:
        def _notify_ws(appt):
            ws_manager.broadcast_sync(
                "appointment_created",
                {"id": appt.id, "token_number": appt.token_number, "source": "telegram"},
            )

        return run_agent_turn(
            db=db,
            telegram_id=str(user.id),
            username=user.username or "",
            first_name=user.first_name or "Patient",
            message=text,
            on_booking_created=_notify_ws,
        )
    finally:
        db.close()


async def start_cmd(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return
    res = _run_turn_for_telegram(update.effective_user, "/start")
    await update.message.reply_text(res["reply"], reply_markup=_build_keyboard(res.get("metadata")))


async def handle_message(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text or not update.effective_user:
        return
    res = _run_turn_for_telegram(update.effective_user, update.message.text)
    await update.message.reply_text(res["reply"], reply_markup=_build_keyboard(res.get("metadata")))


_HANDLED_CALLBACK_MESSAGES: set[tuple[int, int]] = set()


async def handle_callback(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return
    await query.answer()

    # Ensure an inline keyboard message can only be triggered once
    if query.message:
        msg_key = (query.message.chat_id, query.message.message_id)
        if msg_key in _HANDLED_CALLBACK_MESSAGES:
            return
        _HANDLED_CALLBACK_MESSAGES.add(msg_key)
        if len(_HANDLED_CALLBACK_MESSAGES) > 1000:
            _HANDLED_CALLBACK_MESSAGES.clear()
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass

    res = _run_turn_for_telegram(update.effective_user, query.data)
    if query.message:
        await query.message.reply_text(res["reply"], reply_markup=_build_keyboard(res.get("metadata")))


def build_telegram_application() -> Application | None:
    settings = get_settings()
    if not settings.TELEGRAM_BOT_TOKEN:
        return None
    app = Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    return app
