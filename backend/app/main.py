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
    init_db()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    tg_app = build_telegram_application()
    reminder_task = None
    if tg_app:
        await tg_app.initialize()
        await tg_app.start()
        if tg_app.updater:
            await tg_app.updater.start_polling()

        reminder_task = asyncio.create_task(reminder_loop())

    yield

    if reminder_task:
        reminder_task.cancel()
        try:
            await reminder_task
        except asyncio.CancelledError:
            pass
    if tg_app:
        if tg_app.updater:
            await tg_app.updater.stop()
        await tg_app.stop()
        await tg_app.shutdown()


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
