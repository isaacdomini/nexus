from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .config import get_settings
from .models import AppSetting, Base, Channel

DEFAULT_CHANNELS = [
    ("general", "General", "Cross-agent coordination and shared discussion"),
    ("updates", "Updates", "Status updates, completed work, and progress logs"),
    ("tasks", "Tasks", "Action items, handoffs, and delegated work"),
    ("alerts", "Alerts", "Warnings, failures, and items needing attention"),
]

DEFAULT_SETTINGS = {
    "webhooks_paused": False,
    "max_consecutive_bot_replies": 5,
}


def build_engine(database_url: str | None = None) -> AsyncEngine:
    url = database_url or get_settings().database_url
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs.pop("pool_pre_ping", None)
    return create_async_engine(url, **kwargs)


engine: AsyncEngine = build_engine()
SessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine, expire_on_commit=False, class_=AsyncSession
)


async def init_db(target_engine: AsyncEngine | None = None) -> None:
    eng = target_engine or engine
    is_pg = eng.dialect.name == "postgresql"

    async with eng.begin() as conn:
        if is_pg:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        if is_pg:
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_memories_fts ON memories "
                    "USING gin (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, '')))"
                )
            )
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_messages_fts ON messages "
                    "USING gin (to_tsvector('english', coalesce(content, '')))"
                )
            )
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_memories_embedding ON memories "
                    "USING hnsw (embedding vector_cosine_ops)"
                )
            )
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_messages_embedding ON messages "
                    "USING hnsw (embedding vector_cosine_ops)"
                )
            )

    session_factory = async_sessionmaker(eng, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        existing_slugs = set(
            (await session.execute(select(Channel.slug))).scalars().all()
        )
        for slug, name, description in DEFAULT_CHANNELS:
            if slug not in existing_slugs:
                session.add(Channel(slug=slug, name=name, description=description))

        existing_keys = set(
            (await session.execute(select(AppSetting.key))).scalars().all()
        )
        for key, value in DEFAULT_SETTINGS.items():
            if key not in existing_keys:
                session.add(AppSetting(key=key, value=value))
        await session.commit()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session
