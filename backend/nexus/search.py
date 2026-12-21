from __future__ import annotations

import math
import re
from typing import Literal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Channel, Memory, Message
from .schemas import SearchHit

TOKEN_RE = re.compile(r"[a-z0-9]+")
RRF_K = 60.0


def _cosine_similarity(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _keyword_score(query: str, text_value: str) -> float:
    q_tokens = set(TOKEN_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    t_tokens = TOKEN_RE.findall(text_value.lower())
    if not t_tokens:
        return 0.0
    t_set = set(t_tokens)
    overlap = len(q_tokens & t_set)
    if overlap == 0:
        return 0.0
    return overlap / len(q_tokens)


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


async def _hybrid_search_postgres(
    db: AsyncSession,
    query: str,
    query_vec: list[float],
    kind: Literal["all", "memories", "messages"],
    namespace: str | None,
    tags: list[str] | None,
    channel: str | None,
    limit: int,
) -> list[SearchHit]:
    hits: list[SearchHit] = []
    vec_str = _vector_literal(query_vec)
    candidate_limit = max(limit * 4, 40)

    if kind in ("all", "memories"):
        sql = text(
            """
            WITH scored AS (
                SELECT
                    id,
                    namespace,
                    title,
                    content,
                    tags,
                    created_at,
                    CASE
                        WHEN embedding IS NOT NULL THEN GREATEST(0.0, 1.0 - (embedding <=> CAST(:vec AS vector)))
                        ELSE 0.0
                    END AS vec_sim,
                    ts_rank(
                        to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, '')),
                        plainto_tsquery('english', :q)
                    ) AS kw_rank
                FROM memories
                WHERE (CAST(:ns AS text) IS NULL OR namespace = CAST(:ns AS text))
            ),
            ranked AS (
                SELECT
                    *,
                    ROW_NUMBER() OVER (ORDER BY vec_sim DESC) AS vec_r,
                    ROW_NUMBER() OVER (ORDER BY kw_rank DESC) AS kw_r
                FROM scored
            )
            SELECT
                id, namespace, title, content, tags, created_at, vec_sim, kw_rank,
                (1.0 / (:k + vec_r)) + (CASE WHEN kw_rank > 0 THEN 1.0 / (:k + kw_r) ELSE 0.0 END) AS rrf
            FROM ranked
            ORDER BY rrf DESC, vec_sim DESC
            LIMIT :lim
            """
        )
        rows = (
            await db.execute(
                sql,
                {"vec": vec_str, "q": query, "ns": namespace, "k": RRF_K, "lim": candidate_limit},
            )
        ).mappings().all()

        req_tags = set(tags or [])
        for row in rows:
            row_tags = list(row["tags"] or [])
            if req_tags and not req_tags.issubset(set(row_tags)):
                continue
            hits.append(
                SearchHit(
                    kind="memory",
                    id=row["id"],
                    score=round(float(row["rrf"]), 6),
                    vector_similarity=round(float(row["vec_sim"]), 4),
                    keyword_rank=round(float(row["kw_rank"]), 4),
                    title=row["title"],
                    content=row["content"],
                    namespace=row["namespace"],
                    tags=row_tags,
                    created_at=row["created_at"],
                )
            )

    if kind in ("all", "messages"):
        sql = text(
            """
            WITH scored AS (
                SELECT
                    m.id,
                    m.content,
                    m.author_name,
                    m.parent_id,
                    m.created_at,
                    c.slug AS channel_slug,
                    CASE
                        WHEN m.embedding IS NOT NULL THEN GREATEST(0.0, 1.0 - (m.embedding <=> CAST(:vec AS vector)))
                        ELSE 0.0
                    END AS vec_sim,
                    ts_rank(
                        to_tsvector('english', coalesce(m.content, '')),
                        plainto_tsquery('english', :q)
                    ) AS kw_rank
                FROM messages m
                JOIN channels c ON c.id = m.channel_id
                WHERE (CAST(:ch AS text) IS NULL OR c.slug = CAST(:ch AS text))
            ),
            ranked AS (
                SELECT
                    *,
                    ROW_NUMBER() OVER (ORDER BY vec_sim DESC) AS vec_r,
                    ROW_NUMBER() OVER (ORDER BY kw_rank DESC) AS kw_r
                FROM scored
            )
            SELECT
                id, content, author_name, parent_id, created_at, channel_slug, vec_sim, kw_rank,
                (1.0 / (:k + vec_r)) + (CASE WHEN kw_rank > 0 THEN 1.0 / (:k + kw_r) ELSE 0.0 END) AS rrf
            FROM ranked
            ORDER BY rrf DESC, vec_sim DESC
            LIMIT :lim
            """
        )
        rows = (
            await db.execute(
                sql,
                {"vec": vec_str, "q": query, "ch": channel, "k": RRF_K, "lim": candidate_limit},
            )
        ).mappings().all()

        for row in rows:
            hits.append(
                SearchHit(
                    kind="message",
                    id=row["id"],
                    score=round(float(row["rrf"]), 6),
                    vector_similarity=round(float(row["vec_sim"]), 4),
                    keyword_rank=round(float(row["kw_rank"]), 4),
                    content=row["content"],
                    channel_slug=row["channel_slug"],
                    author_name=row["author_name"],
                    parent_id=row["parent_id"],
                    created_at=row["created_at"],
                )
            )

    hits.sort(key=lambda h: (h.score, h.vector_similarity), reverse=True)
    return hits[:limit]


async def _hybrid_search_python(
    db: AsyncSession,
    query: str,
    query_vec: list[float],
    kind: Literal["all", "memories", "messages"],
    namespace: str | None,
    tags: list[str] | None,
    channel: str | None,
    limit: int,
) -> list[SearchHit]:
    hits: list[SearchHit] = []

    if kind in ("all", "memories"):
        stmt = select(Memory)
        if namespace:
            stmt = stmt.where(Memory.namespace == namespace)
        memories = (await db.execute(stmt)).scalars().all()
        req_tags = set(tags or [])
        filtered = [m for m in memories if not req_tags or req_tags.issubset(set(m.tags or []))]

        scored = [
            (
                m,
                max(0.0, _cosine_similarity(query_vec, m.embedding)),
                _keyword_score(query, f"{m.title} {m.content}"),
            )
            for m in filtered
        ]
        vec_order = {m.id: i + 1 for i, (m, _, _) in enumerate(sorted(scored, key=lambda x: x[1], reverse=True))}
        kw_order = {m.id: i + 1 for i, (m, _, _) in enumerate(sorted(scored, key=lambda x: x[2], reverse=True))}

        for m, vec_sim, kw_rank in scored:
            rrf = (1.0 / (RRF_K + vec_order[m.id])) + ((1.0 / (RRF_K + kw_order[m.id])) if kw_rank > 0 else 0.0)
            hits.append(
                SearchHit(
                    kind="memory",
                    id=m.id,
                    score=round(rrf, 6),
                    vector_similarity=round(vec_sim, 4),
                    keyword_rank=round(kw_rank, 4),
                    title=m.title,
                    content=m.content,
                    namespace=m.namespace,
                    tags=list(m.tags or []),
                    created_at=m.created_at,
                )
            )

    if kind in ("all", "messages"):
        stmt = select(Message, Channel.slug).join(Channel, Message.channel_id == Channel.id)
        if channel:
            stmt = stmt.where(Channel.slug == channel)
        rows = (await db.execute(stmt)).all()

        scored_m = [
            (
                msg,
                slug,
                max(0.0, _cosine_similarity(query_vec, msg.embedding)),
                _keyword_score(query, msg.content),
            )
            for msg, slug in rows
        ]
        vec_order = {msg.id: i + 1 for i, (msg, _, _, _) in enumerate(sorted(scored_m, key=lambda x: x[2], reverse=True))}
        kw_order = {msg.id: i + 1 for i, (msg, _, _, _) in enumerate(sorted(scored_m, key=lambda x: x[3], reverse=True))}

        for msg, slug, vec_sim, kw_rank in scored_m:
            rrf = (1.0 / (RRF_K + vec_order[msg.id])) + ((1.0 / (RRF_K + kw_order[msg.id])) if kw_rank > 0 else 0.0)
            hits.append(
                SearchHit(
                    kind="message",
                    id=msg.id,
                    score=round(rrf, 6),
                    vector_similarity=round(vec_sim, 4),
                    keyword_rank=round(kw_rank, 4),
                    content=msg.content,
                    channel_slug=slug,
                    author_name=msg.author_name,
                    parent_id=msg.parent_id,
                    created_at=msg.created_at,
                )
            )

    hits.sort(key=lambda h: (h.score, h.vector_similarity), reverse=True)
    return hits[:limit]


async def hybrid_search(
    db: AsyncSession,
    query: str,
    query_vec: list[float],
    kind: Literal["all", "memories", "messages"] = "all",
    namespace: str | None = None,
    tags: list[str] | None = None,
    channel: str | None = None,
    limit: int = 10,
) -> list[SearchHit]:
    dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect_name == "postgresql":
        return await _hybrid_search_postgres(
            db, query, query_vec, kind, namespace, tags, channel, limit
        )
    return await _hybrid_search_python(
        db, query, query_vec, kind, namespace, tags, channel, limit
    )
