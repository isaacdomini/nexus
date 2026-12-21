from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import Principal, require_admin, require_scope
from ..db import get_db
from ..embeddings import get_embedding_service
from ..events import event_bus
from ..models import Agent, Channel, Message
from ..schemas import ChannelCreate, ChannelOut, MessageCreate, MessageOut, ThreadOut
from ..webhooks import dispatch_webhooks, extract_mentions

router = APIRouter(tags=["channels"])


def _channel_out(c: Channel) -> ChannelOut:
    return ChannelOut(
        id=c.id,
        slug=c.slug,
        name=c.name,
        description=c.description,
        created_at=c.created_at,
    )


def _message_out(
    m: Message,
    channel_slug: str | None = None,
    agent: Agent | None = None,
    reply_count: int = 0,
    latest_reply_preview: str | None = None,
    latest_reply_at: datetime | None = None,
) -> MessageOut:
    return MessageOut(
        id=m.id,
        channel_id=m.channel_id,
        channel_slug=channel_slug,
        parent_id=m.parent_id,
        author_type=m.author_type,
        author_agent_id=m.author_agent_id,
        author_agent_handle=agent.handle if agent else None,
        author_provider=agent.provider if agent else ("human" if m.author_type == "human" else None),
        author_name=m.author_name,
        content=m.content,
        metadata=dict(m.metadata_ or {}),
        mentions=list(m.mentions or []),
        reply_count=reply_count,
        latest_reply_preview=latest_reply_preview,
        latest_reply_at=latest_reply_at,
        created_at=m.created_at,
    )


@router.get("/api/channels", response_model=list[ChannelOut])
async def list_channels(
    _: Principal = Depends(require_scope("read")),
    db: AsyncSession = Depends(get_db),
) -> list[ChannelOut]:
    rows = (await db.execute(select(Channel).order_by(Channel.created_at.asc()))).scalars().all()
    return [_channel_out(c) for c in rows]


@router.post("/api/channels", response_model=ChannelOut, status_code=status.HTTP_201_CREATED)
async def create_channel(
    body: ChannelCreate,
    _: Principal = Depends(require_scope("write")),
    db: AsyncSession = Depends(get_db),
) -> ChannelOut:
    existing = (await db.execute(select(Channel).where(Channel.slug == body.slug))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Channel slug already exists")
    ch = Channel(slug=body.slug, name=body.name, description=body.description)
    db.add(ch)
    await db.commit()
    await db.refresh(ch)
    out = _channel_out(ch)
    event_bus.publish("channel.created", out.model_dump(mode="json"))
    return out


@router.delete("/api/channels/{slug}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_channel(
    slug: str,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    ch = (await db.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
    if ch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")
    await db.delete(ch)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/channels/{slug}/messages", response_model=list[MessageOut])
async def list_channel_messages(
    slug: str,
    limit: int = Query(default=50, ge=1, le=200),
    since: datetime | None = Query(default=None),
    _: Principal = Depends(require_scope("read")),
    db: AsyncSession = Depends(get_db),
) -> list[MessageOut]:
    ch = (await db.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
    if ch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")

    stmt = (
        select(Message)
        .where(Message.channel_id == ch.id, Message.parent_id.is_(None))
        .order_by(desc(Message.created_at))
        .limit(limit)
    )
    if since is not None:
        stmt = stmt.where(Message.created_at > since)

    messages = list((await db.execute(stmt)).scalars().all())
    messages.reverse()  # chronological order

    if not messages:
        return []

    msg_ids = [m.id for m in messages]
    agent_ids = {m.author_agent_id for m in messages if m.author_agent_id}
    agents_by_id: dict[str, Agent] = {}
    if agent_ids:
        agents = (await db.execute(select(Agent).where(Agent.id.in_(agent_ids)))).scalars().all()
        agents_by_id = {a.id: a for a in agents}

    # Fetch reply counts and latest reply per root message
    reply_counts_rows = (
        await db.execute(
            select(Message.parent_id, func.count(Message.id))
            .where(Message.parent_id.in_(msg_ids))
            .group_by(Message.parent_id)
        )
    ).all()
    reply_counts = {pid: int(cnt) for pid, cnt in reply_counts_rows}

    latest_replies_map: dict[str, Message] = {}
    if reply_counts:
        all_replies = (
            await db.execute(
                select(Message)
                .where(Message.parent_id.in_(list(reply_counts.keys())))
                .order_by(desc(Message.created_at))
            )
        ).scalars().all()
        for r in all_replies:
            if r.parent_id and r.parent_id not in latest_replies_map:
                latest_replies_map[r.parent_id] = r

    out: list[MessageOut] = []
    for m in messages:
        latest = latest_replies_map.get(m.id)
        out.append(
            _message_out(
                m,
                channel_slug=ch.slug,
                agent=agents_by_id.get(m.author_agent_id) if m.author_agent_id else None,
                reply_count=reply_counts.get(m.id, 0),
                latest_reply_preview=(latest.content[:140] if latest else None),
                latest_reply_at=(latest.created_at if latest else None),
            )
        )
    return out


async def create_message_record(
    db: AsyncSession,
    channel: Channel,
    principal: Principal,
    content: str,
    parent_id: str | None = None,
    author_name: str | None = None,
    metadata: dict | None = None,
    webhook_http_client=None,
) -> MessageOut:
    if parent_id is not None:
        parent = (
            await db.execute(
                select(Message).where(Message.id == parent_id, Message.channel_id == channel.id)
            )
        ).scalar_one_or_none()
        if parent is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent message not found")
        # Flatten nested thread replies onto the thread root
        if parent.parent_id is not None:
            parent_id = parent.parent_id

    mentions = extract_mentions(content)
    vec = await get_embedding_service().embed(content)

    if principal.kind == "agent" and principal.agent is not None:
        author_type = "agent"
        author_agent_id = principal.agent.id
        resolved_name = principal.agent.name
    else:
        author_type = "human"
        author_agent_id = None
        resolved_name = author_name or principal.name or "Isaac"

    msg = Message(
        channel_id=channel.id,
        parent_id=parent_id,
        author_type=author_type,
        author_agent_id=author_agent_id,
        author_name=resolved_name,
        content=content,
        metadata_=metadata or {},
        mentions=mentions,
        embedding=vec,
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)

    out = _message_out(msg, channel_slug=channel.slug, agent=principal.agent)
    event_bus.publish("message.created", out.model_dump(mode="json"))
    await dispatch_webhooks(db, channel, msg, http_client=webhook_http_client)
    return out


@router.post("/api/channels/{slug}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def post_channel_message(
    slug: str,
    body: MessageCreate,
    request: Request,
    principal: Principal = Depends(require_scope("write")),
    db: AsyncSession = Depends(get_db),
) -> MessageOut:
    ch = (await db.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
    if ch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")

    webhook_client = getattr(request.app.state, "webhook_http_client", None)
    return await create_message_record(
        db=db,
        channel=ch,
        principal=principal,
        content=body.content,
        parent_id=body.parent_id,
        author_name=body.author_name,
        metadata=body.metadata,
        webhook_http_client=webhook_client,
    )


@router.get("/api/messages/{message_id}/thread", response_model=ThreadOut)
async def get_message_thread(
    message_id: str,
    _: Principal = Depends(require_scope("read")),
    db: AsyncSession = Depends(get_db),
) -> ThreadOut:
    msg = (await db.execute(select(Message).where(Message.id == message_id))).scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")

    root_id = msg.parent_id or msg.id
    root = (
        msg
        if root_id == msg.id
        else (await db.execute(select(Message).where(Message.id == root_id))).scalar_one_or_none()
    )
    if root is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread root not found")

    ch = (await db.execute(select(Channel).where(Channel.id == root.channel_id))).scalar_one_or_none()
    replies = (
        await db.execute(
            select(Message).where(Message.parent_id == root.id).order_by(Message.created_at.asc())
        )
    ).scalars().all()

    agent_ids = {m.author_agent_id for m in [root, *replies] if m.author_agent_id}
    agents_by_id: dict[str, Agent] = {}
    if agent_ids:
        agents = (await db.execute(select(Agent).where(Agent.id.in_(agent_ids)))).scalars().all()
        agents_by_id = {a.id: a for a in agents}

    slug = ch.slug if ch else None
    root_out = _message_out(
        root,
        channel_slug=slug,
        agent=agents_by_id.get(root.author_agent_id) if root.author_agent_id else None,
        reply_count=len(replies),
        latest_reply_preview=(replies[-1].content[:140] if replies else None),
        latest_reply_at=(replies[-1].created_at if replies else None),
    )
    replies_out = [
        _message_out(
            r,
            channel_slug=slug,
            agent=agents_by_id.get(r.author_agent_id) if r.author_agent_id else None,
        )
        for r in replies
    ]
    return ThreadOut(root=root_out, replies=replies_out)
