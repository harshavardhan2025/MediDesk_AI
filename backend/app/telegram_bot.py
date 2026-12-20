import asyncio
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from app.agents.supervisor import run_agent_turn
from app.config import get_settings
from app.database import SessionLocal
from app.ws import ws_manager

logger = logging.getLogger(__name__)


def _build_markup(res: dict):
    buttons = res.get("metadata", {}).get("buttons") or []
    if not buttons:
        return None
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(b["text"], callback_data=b["callback_data"]) for b in row] for row in buttons]
    )


def _run_turn_sync(telegram_id: str, username: str, first_name: str, message: str) -> dict:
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


async def _send_reply(target_message, res: dict):
    markup = _build_markup(res)
    try:
        await target_message.reply_text(res["reply"], parse_mode="Markdown", reply_markup=markup)
    except BadRequest:
        await target_message.reply_text(res["reply"], reply_markup=markup)
    except Exception:
        logger.exception("Failed to send Telegram reply")


async def start_cmd(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return
    user = update.effective_user
    res = await asyncio.to_thread(
        _run_turn_sync,
        str(user.id),
        user.username or "",
        user.first_name or "Patient",
        "/start",
    )
    await _send_reply(update.message, res)


async def handle_command_alias(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text or not update.effective_user:
        return
    user = update.effective_user
    try:
        await update.effective_chat.send_action(ChatAction.TYPING)
    except Exception:
        pass
    res = await asyncio.to_thread(
        _run_turn_sync,
        str(user.id),
        user.username or "",
        user.first_name or "Patient",
        update.message.text,
    )
    await _send_reply(update.message, res)


async def handle_message(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text or not update.effective_user:
        return

    user = update.effective_user
    try:
        await update.effective_chat.send_action(ChatAction.TYPING)
    except Exception:
        pass

    res = await asyncio.to_thread(
        _run_turn_sync,
        str(user.id),
        user.username or "",
        user.first_name or "Patient",
        update.message.text,
    )
    await _send_reply(update.message, res)


async def handle_callback(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data or not query.from_user:
        return
    try:
        await query.answer()
    except Exception:
        pass
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass
    user = query.from_user
    res = await asyncio.to_thread(
        _run_turn_sync,
        str(user.id),
        user.username or "",
        user.first_name or "Patient",
        query.data,
    )
    if query.message:
        await _send_reply(query.message, res)


def build_telegram_application() -> Application | None:
    settings = get_settings()
    if not settings.TELEGRAM_BOT_TOKEN:
        return None
    app = Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler(["book", "myappointments", "cancel", "reset", "menu"], handle_command_alias))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    return app
