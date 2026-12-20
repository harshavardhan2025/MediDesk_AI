import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.routers import (
    analytics_router,
    appointments_router,
    auth_router,
    doctors_router,
    hospital_router,
    knowledge_router,
    telegram_router,
)
from app.seed import seed_database
from app.services.reminders import process_due_reminders
from app.telegram_bot import build_telegram_application
from app.ws import ws_manager

settings = get_settings()
logger = logging.getLogger(__name__)


def process_reminders_once():
    r_db = SessionLocal()
    try:
        process_due_reminders(r_db)
    finally:
        r_db.close()


async def reminder_loop():
    while True:
        try:
            await asyncio.to_thread(process_reminders_once)
        except Exception:
            logger.exception("Reminder processing failed")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ws_manager.set_loop(asyncio.get_running_loop())
    init_db()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    tg_app = None
    reminder_task = None
    mode = (settings.TELEGRAM_MODE or "auto").strip().lower()
    if mode != "off":
        try:
            tg_app = build_telegram_application()
        except Exception:
            logger.exception("Failed to build Telegram application")
            tg_app = None

    if tg_app:
        start_polling = mode == "polling"
        if mode == "auto":
            try:
                await tg_app.initialize()
                info = await tg_app.bot.get_webhook_info()
                start_polling = not bool(info.url)
                if info.url:
                    logger.info("Telegram webhook is active (%s); skipping polling startup.", info.url)
            except Exception:
                logger.exception("Failed to initialize Telegram bot or inspect webhook info")
                tg_app = None
        else:
            try:
                await tg_app.initialize()
            except Exception:
                logger.exception("Failed to initialize Telegram bot")
                tg_app = None

        if tg_app and start_polling:
            try:
                await tg_app.start()
                if tg_app.updater:
                    await tg_app.updater.start_polling(drop_pending_updates=False)
                logger.info("Telegram polling started.")
            except Exception:
                logger.exception("Failed to start Telegram polling; API will continue running.")
                try:
                    await tg_app.shutdown()
                except Exception:
                    pass
                tg_app = None

        if settings.TELEGRAM_BOT_TOKEN:
            reminder_task = asyncio.create_task(reminder_loop())

    yield

    if reminder_task:
        reminder_task.cancel()
        try:
            await reminder_task
        except asyncio.CancelledError:
            pass
    if tg_app:
        try:
            if tg_app.updater and tg_app.updater.running:
                await tg_app.updater.stop()
            if tg_app.running:
                await tg_app.stop()
            await tg_app.shutdown()
        except Exception:
            logger.exception("Error while shutting down Telegram application")
    ws_manager.set_loop(None)


app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan)

origins = [o.strip().rstrip("/") for o in settings.CORS_ORIGINS.split(",") if o.strip()]
for default_origin in ("https://medidesk-27.vercel.app", "http://localhost:5173", "http://localhost:5174"):
    if default_origin not in origins:
        origins.append(default_origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

upload_path = Path(settings.UPLOAD_DIR)
upload_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(upload_path)), name="uploads")

app.include_router(auth_router.router)
app.include_router(hospital_router.router)
app.include_router(doctors_router.router)
app.include_router(appointments_router.router)
app.include_router(analytics_router.router)
app.include_router(knowledge_router.router)
app.include_router(telegram_router.router)


@app.get("/health")
@app.get("/api/health")
def health():
    return {"status": "healthy", "service": "MediDesk", "app": settings.APP_NAME}


@app.websocket("/ws/dashboard")
async def dashboard_websocket(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
