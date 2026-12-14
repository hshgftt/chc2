from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

_is_sqlite = settings.db_url.startswith("sqlite")

engine = create_engine(
    settings.db_url,
    echo=False,
    pool_pre_ping=True,
    # SQLite 需要允许跨线程（FastAPI 线程池），PG 忽略该参数
    connect_args={"check_same_thread": False} if _is_sqlite else {},
)

if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - 连接级钩子
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")   # 默认关闭，必须显式开
        cur.execute("PRAGMA journal_mode=WAL")  # 读写并发，避免写锁阻塞读
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()