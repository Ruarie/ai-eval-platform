from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import settings
from .models import Base  # noqa: F401  re-export：migrations/env.py 依赖此入口

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    # 显式连接池边界：默认 pool_size=5 且无回收，长连接会被 PG / 中间件
    # 单方面断开，池耗尽时请求会无限等待。
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=30,
    pool_recycle=1800,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

# Agent 回合写者专用连接池。
#
# 每个进行中的回合要整轮持有一条带会话 advisory lock 的连接（见 SessionLog.claim）。
# 旧实现从请求池里取，约 30 个并发回合就把请求池占满，之后所有 REST/WS 请求
# 在 30s 后超时 → 整站 500。独立池把回合占用与请求隔离：回合多了只会让新回合
# 等待并收到「会话正在执行」类错误，不会拖垮登录、列表等普通接口。
writer_engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=settings.db_writer_pool_size,
    max_overflow=0,
    pool_timeout=10,
    pool_recycle=1800,
    future=True,
)


def get_db():
    """请求级会话：异常时显式回滚，避免脏事务随连接归还池中。"""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
