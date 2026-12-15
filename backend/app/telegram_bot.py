import logging
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from app.agents.supervisor import run_agent_turn
from app.config import get_settings
from app.database import SessionLocal
from app.ws import ws_manager

logger = logging.getLogger(__name__)


async def start_cmd(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    await update.message.reply_text(
        "Welcome to MediDesk Hospital AI Assistant!\n"
        "You can:\n"
        "- Say 'Book an appointment' or 'List doctors' to see doctors, fees, and real-time slots\n"
        "- Say 'Cancel appointment' to cancel or request cancellation\n"
        "- Ask about hospital visiting hours, facilities, insurance, or policies"
    )


def _build_markup(res: dict):
    buttons = res.get("metadata", {}).get("buttons") or []
    if not buttons:
        return None
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(b["text"], callback_data=b["callback_data"]) for b in row] for row in buttons]
    )


async def handle_message(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text or not update.effective_user:
        return

    user = update.effective_user
    try:
        await update.effective_chat.send_action(ChatAction.TYPING)
    except Exception:
        pass
    db = SessionLocal()
    try:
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
            message=update.message.text,
            on_booking_created=_notify_ws,
        )
        markup = _build_markup(res)
        try:
            await update.message.reply_text(res["reply"], parse_mode="Markdown", reply_markup=markup)
        except Exception:
            await update.message.reply_text(res["reply"], reply_markup=markup)
    finally:
        db.close()


async def handle_callback(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data or not query.from_user:
        return
    await query.answer()
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass
    user = query.from_user
    db = SessionLocal()
    try:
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
            message=query.data,
            on_booking_created=_notify_ws,
        )
        markup = _build_markup(res)
        if query.message:
            try:
                await query.message.reply_text(res["reply"], parse_mode="Markdown", reply_markup=markup)
            except Exception:
                await query.message.reply_text(res["reply"], reply_markup=markup)
    finally:
        db.close()


def build_telegram_application() -> Application | None:
    settings = get_settings()
    if not settings.TELEGRAM_BOT_TOKEN:
        return None
    app = Application.builder().token(settings.TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    return app
