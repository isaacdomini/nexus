from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import Principal, require_scope
from ..db import get_db
from ..embeddings import get_embedding_service
from ..events import event_bus
from ..models import Memory, utcnow
from ..schemas import (
    MemoryCreate,
    MemoryOut,
    MemorySearchRequest,
    MemoryUpdate,
    SearchResponse,
)
from ..search import hybrid_search

router = APIRouter(tags=["memories"])


def _memory_out(m: Memory) -> MemoryOut:
    return MemoryOut(
        id=m.id,
        namespace=m.namespace,
        title=m.title,
        content=m.content,
        tags=list(m.tags or []),
        source_agent_id=m.source_agent_id,
        source_message_id=m.source_message_id,
        metadata=dict(m.metadata_ or {}),
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


@router.get("/api/memories", response_model=list[MemoryOut])
async def list_memories(
    namespace: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _: Principal = Depends(require_scope("memory")),
    db: AsyncSession = Depends(get_db),
) -> list[MemoryOut]:
    stmt = select(Memory).order_by(desc(Memory.updated_at)).limit(limit)
    if namespace:
        stmt = stmt.where(Memory.namespace == namespace)
    rows = (await db.execute(stmt)).scalars().all()
    if tag:
        rows = [m for m in rows if tag in (m.tags or [])]
    return [_memory_out(m) for m in rows]


@router.post("/api/memories", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
async def create_memory(
    body: MemoryCreate,
    principal: Principal = Depends(require_scope("memory")),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    vec = await get_embedding_service().embed(f"{body.title}\n{body.content}")
    mem = Memory(
        namespace=body.namespace,
        title=body.title,
        content=body.content,
        tags=body.tags,
        source_agent_id=principal.agent.id if principal.agent else None,
        source_message_id=body.source_message_id,
        metadata_=body.metadata,
        embedding=vec,
    )
    db.add(mem)
    await db.commit()
    await db.refresh(mem)
    out = _memory_out(mem)
    event_bus.publish("memory.created", out.model_dump(mode="json"))
    return out


@router.get("/api/memories/{memory_id}", response_model=MemoryOut)
async def get_memory(
    memory_id: str,
    _: Principal = Depends(require_scope("memory")),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    mem = (await db.execute(select(Memory).where(Memory.id == memory_id))).scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    return _memory_out(mem)


@router.patch("/api/memories/{memory_id}", response_model=MemoryOut)
async def update_memory(
    memory_id: str,
    body: MemoryUpdate,
    _: Principal = Depends(require_scope("memory")),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    mem = (await db.execute(select(Memory).where(Memory.id == memory_id))).scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")

    reembed = False
    if body.title is not None:
        mem.title = body.title
        reembed = True
    if body.content is not None:
        mem.content = body.content
        reembed = True
    if body.namespace is not None:
        mem.namespace = body.namespace
    if body.tags is not None:
        mem.tags = body.tags
    if body.metadata is not None:
        mem.metadata_ = body.metadata

    if reembed:
        mem.embedding = await get_embedding_service().embed(f"{mem.title}\n{mem.content}")
    mem.updated_at = utcnow()

    await db.commit()
    await db.refresh(mem)
    out = _memory_out(mem)
    event_bus.publish("memory.updated", out.model_dump(mode="json"))
    return out


@router.delete("/api/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_memory(
    memory_id: str,
    _: Principal = Depends(require_scope("memory")),
    db: AsyncSession = Depends(get_db),
) -> Response:
    mem = (await db.execute(select(Memory).where(Memory.id == memory_id))).scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    await db.delete(mem)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/api/memories/search", response_model=SearchResponse)
async def search_memories(
    body: MemorySearchRequest,
    _: Principal = Depends(require_scope("memory")),
    db: AsyncSession = Depends(get_db),
) -> SearchResponse:
    q_vec = await get_embedding_service().embed(body.query)
    hits = await hybrid_search(
        db=db,
        query=body.query,
        query_vec=q_vec,
        kind="memories",
        namespace=body.namespace,
        tags=body.tags,
        limit=body.limit,
    )
    return SearchResponse(query=body.query, results=hits)


@router.get("/api/search", response_model=SearchResponse)
async def search_all(
    q: str = Query(min_length=1, max_length=2000),
    kind: Literal["all", "memories", "messages"] = Query(default="all"),
    namespace: str | None = Query(default=None),
    tags: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    limit: int = Query(default=15, ge=1, le=50),
    _: Principal = Depends(require_scope("read")),
    db: AsyncSession = Depends(get_db),
) -> SearchResponse:
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
    q_vec = await get_embedding_service().embed(q)
    hits = await hybrid_search(
        db=db,
        query=q,
        query_vec=q_vec,
        kind=kind,
        namespace=namespace,
        tags=tag_list,
        channel=channel,
        limit=limit,
    )
    return SearchResponse(query=q, results=hits)
