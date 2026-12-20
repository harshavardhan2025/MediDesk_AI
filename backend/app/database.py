from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import get_settings

settings = get_settings()

db_url = settings.DATABASE_URL
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

is_sqlite = db_url.startswith("sqlite")

connect_args: dict = {}
if is_sqlite:
    connect_args["check_same_thread"] = False
else:
    if "supabase.com" in db_url or "supabase.co" in db_url:
        if "sslmode=" not in db_url:
            sep = "&" if "?" in db_url else "?"
            db_url = f"{db_url}{sep}sslmode=require"
    # Disable server-side prepared statements when using Supabase Transaction Pooler (port 6543)
    if ":6543/" in db_url or "pgbouncer=true" in db_url.lower():
        connect_args["prepare_threshold"] = None

engine = create_engine(
    db_url,
    connect_args=connect_args,
    pool_pre_ping=not is_sqlite,
    future=True,
)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    if not is_sqlite:
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        except Exception:
            # Managed Postgres plans without pgvector still work via JSON embeddings
            pass
    Base.metadata.create_all(bind=engine)

    # Lightweight column migration for existing local databases
    migrations = [
        ("patients", "age", "INTEGER"),
        ("patients", "city", "VARCHAR(120)"),
        ("appointments", "telegram_id", "VARCHAR(64)"),
    ]
    inspector = inspect(engine)
    for table_name, col_name, col_type in migrations:
        existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
        if col_name not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"))

    if not is_sqlite:
        for table_name, col_name in (("hospitals", "logo_url"), ("doctors", "photo_url")):
            try:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table_name} ALTER COLUMN {col_name} TYPE TEXT"))
            except Exception:
                pass
