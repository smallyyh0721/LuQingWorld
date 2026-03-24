"""
Database connection and session management.
"""
import threading
import time

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as SQLAlchemySession, declarative_base, sessionmaker
from app.core.config import settings


SQLITE_WRITE_LOCK = threading.RLock()
SQLITE_RETRY_ATTEMPTS = 5


def _is_sqlite_database() -> bool:
    return settings.DATABASE_URL.startswith("sqlite")


def _is_database_locked_error(exc: OperationalError) -> bool:
    return "database is locked" in str(exc).lower()


class RetryingSession(SQLAlchemySession):
    """SQLAlchemy session with pragmatic SQLite write serialization and retries."""

    def flush(self, objects=None):  # type: ignore[override]
        if not _is_sqlite_database():
            return super().flush(objects)

        for attempt in range(SQLITE_RETRY_ATTEMPTS):
            try:
                with SQLITE_WRITE_LOCK:
                    return super().flush(objects)
            except OperationalError as exc:
                self.rollback()
                if not _is_database_locked_error(exc) or attempt == SQLITE_RETRY_ATTEMPTS - 1:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def commit(self):  # type: ignore[override]
        if not _is_sqlite_database():
            return super().commit()

        for attempt in range(SQLITE_RETRY_ATTEMPTS):
            try:
                with SQLITE_WRITE_LOCK:
                    return super().commit()
            except OperationalError as exc:
                self.rollback()
                if not _is_database_locked_error(exc) or attempt == SQLITE_RETRY_ATTEMPTS - 1:
                    raise
                time.sleep(0.1 * (attempt + 1))

# Create engine
engine = create_engine(
    settings.DATABASE_URL,
    connect_args={
        "check_same_thread": False,
        "timeout": 30,
    },  # SQLite specific
)

# Session factory
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    class_=RetryingSession,
)

# Base class for models
Base = declarative_base()


@event.listens_for(engine, "connect")
def _configure_sqlite(dbapi_connection, connection_record):  # pragma: no cover - runtime-only
    """Reduce SQLite lock contention for local concurrent writes."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout = 30000")
        cursor.execute("PRAGMA journal_mode = WAL")
        cursor.execute("PRAGMA synchronous = NORMAL")
        cursor.execute("PRAGMA foreign_keys = ON")
    finally:
        cursor.close()


def get_db():
    """Dependency to get database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initialize database tables."""
    from app.models.models import (
        UserModel,
        SessionModel,
        MessageModel,
        MemoryModel,
        MessageReviewEventModel,
        PersonaBaseImageModel,
        ChannelUserBindingModel,
        ChatTaskModel,
        ImageEventModel,
    )
    Base.metadata.create_all(bind=engine)
    _apply_lightweight_sqlite_migrations()


def _apply_lightweight_sqlite_migrations():
    """
    Apply minimal SQLite schema fixes for local/dev environments.

    SQLite does not support automatic ALTER through SQLAlchemy create_all.
    This keeps existing local DB files usable when columns are added.
    """
    if not settings.DATABASE_URL.startswith("sqlite"):
        return

    with engine.begin() as conn:
        inspector = inspect(conn)
        tables = set(inspector.get_table_names())
        if "memories" not in tables:
            return

        memory_columns = {col["name"] for col in inspector.get_columns("memories")}
        if "stability" not in memory_columns:
            conn.execute(text("ALTER TABLE memories ADD COLUMN stability FLOAT DEFAULT 1.0"))
        if "memory_key" not in memory_columns:
            conn.execute(text("ALTER TABLE memories ADD COLUMN memory_key VARCHAR"))
        if "trigger_tags_json" not in memory_columns:
            conn.execute(text("ALTER TABLE memories ADD COLUMN trigger_tags_json TEXT DEFAULT '[]'"))
        if "meta_json" not in memory_columns:
            conn.execute(text("ALTER TABLE memories ADD COLUMN meta_json TEXT DEFAULT '{}'"))

        if "sessions" in tables:
            session_columns = {col["name"] for col in inspector.get_columns("sessions")}
            if "relationship_stage" not in session_columns:
                conn.execute(text("ALTER TABLE sessions ADD COLUMN relationship_stage VARCHAR"))
            if "low_affection_streak" not in session_columns:
                conn.execute(text("ALTER TABLE sessions ADD COLUMN low_affection_streak INTEGER DEFAULT 0"))
            if "breakup_reason" not in session_columns:
                conn.execute(text("ALTER TABLE sessions ADD COLUMN breakup_reason VARCHAR"))
            if "memory_cursor_message_id" not in session_columns:
                conn.execute(text("ALTER TABLE sessions ADD COLUMN memory_cursor_message_id INTEGER"))
            if "memory_dirty" not in session_columns:
                conn.execute(text("ALTER TABLE sessions ADD COLUMN memory_dirty INTEGER DEFAULT 0"))

        if "chat_tasks" in tables:
            task_columns = {col["name"] for col in inspector.get_columns("chat_tasks")}
            if "ai_message_id" not in task_columns:
                conn.execute(text("ALTER TABLE chat_tasks ADD COLUMN ai_message_id INTEGER"))
            if "responded_message_ids" not in task_columns:
                conn.execute(text("ALTER TABLE chat_tasks ADD COLUMN responded_message_ids TEXT DEFAULT '[]'"))
            if "result_json" not in task_columns:
                conn.execute(text("ALTER TABLE chat_tasks ADD COLUMN result_json TEXT"))

        if "messages" in tables:
            message_columns = {col["name"] for col in inspector.get_columns("messages")}
            if "audio_url" not in message_columns:
                conn.execute(text("ALTER TABLE messages ADD COLUMN audio_url VARCHAR"))
