from collections.abc import Generator
from urllib.parse import quote_plus

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

# 对密码中的特殊字符进行编码，避免密码包含 @、#、: 等字符时连接地址失效
encoded_password = quote_plus(settings.postgres_password)

DATABASE_URL = (
    f"postgresql+psycopg2://"
    f"{settings.postgres_user}:{encoded_password}"
    f"@{settings.postgres_host}:{settings.postgres_port}"
    f"/{settings.postgres_database}"
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    pool_recycle=1800,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """
    为每一个 FastAPI 请求提供独立的数据库会话。

    请求结束后，无论是否发生异常，都会自动关闭数据库连接。
    """
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
