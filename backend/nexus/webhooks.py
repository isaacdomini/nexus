from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Any

import httpx
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .models import Agent, AppSetting, Channel, Message, WebhookDelivery

MENTION_RE = re.compile(r"(?<![\w@])@([a-zA-Z0-9][a-zA-Z0-9_-]{0,63})")


def extract_mentions(content: str) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for match in MENTION_RE.finditer(content):
        handle = match.group(1).lower()
        if handle not in seen:
            seen.add(handle)
            result.append(handle)
    return result


async def get_app_settings(db: AsyncSession) -> dict[str, Any]:
    rows = (await db.execute(select(AppSetting))).scalars().all()
    data = {
        "webhooks_paused": False,
        "max_consecutive_bot_replies": 5,
    }
    for row in rows:
        data[row.key] = row.value
    return data


async def count_consecutive_bot_replies(db: AsyncSession, message: Message) -> int:
    """Count consecutive recent agent messages in the same thread since the last human message."""
    root_id = message.parent_id or message.id
    stmt = (
        select(Message)
        .where(or_(Message.id == root_id, Message.parent_id == root_id))
        .order_by(desc(Message.created_at), desc(Message.id))
        .limit(50)
    )
    recent = (await db.execute(stmt)).scalars().all()
    count = 0
    for msg in recent:
        if msg.author_type == "agent":
            count += 1
        elif msg.author_type == "human":
            break
    return count


def sign_payload(secret: str, payload_bytes: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def dispatch_webhooks(
    db: AsyncSession,
    channel: Channel,
    message: Message,
    http_client: httpx.AsyncClient | None = None,
) -> list[WebhookDelivery]:
    settings_map = await get_app_settings(db)
    if settings_map.get("webhooks_paused", False):
        return []

    max_replies = int(settings_map.get("max_consecutive_bot_replies", 5))
    mentions = set(message.mentions or [])

    agents = (
        await db.execute(select(Agent).where(Agent.webhook_url.is_not(None), Agent.webhook_url != ""))
    ).scalars().all()

    targets: list[Agent] = []
    for agent in agents:
        if message.author_agent_id and agent.id == message.author_agent_id:
            continue
        is_mentioned = agent.handle.lower() in mentions
        subs = set(agent.subscribed_channels or [])
        is_subscribed = message.author_type == "human" and (channel.slug in subs or "*" in subs)
        if is_mentioned or is_subscribed:
            targets.append(agent)

    if not targets:
        return []

    consecutive_bots = await count_consecutive_bot_replies(db, message)
    cfg = get_settings()
    root_id = message.parent_id or message.id

    # Gather recent thread context
    thread_stmt = (
        select(Message)
        .where(or_(Message.id == root_id, Message.parent_id == root_id))
        .order_by(Message.created_at.asc())
        .limit(20)
    )
    thread_msgs = (await db.execute(thread_stmt)).scalars().all()

    payload_obj = {
        "event": "message.created",
        "channel": {"id": channel.id, "slug": channel.slug, "name": channel.name},
        "message": {
            "id": message.id,
            "parent_id": message.parent_id,
            "author_type": message.author_type,
            "author_name": message.author_name,
            "content": message.content,
            "mentions": message.mentions,
            "created_at": message.created_at.isoformat(),
        },
        "thread": [
            {
                "id": m.id,
                "author_type": m.author_type,
                "author_name": m.author_name,
                "content": m.content,
                "created_at": m.created_at.isoformat(),
            }
            for m in thread_msgs
        ],
        "reply_url": f"{cfg.nexus_public_url.rstrip('/')}/api/channels/{channel.slug}/messages",
    }
    payload_bytes = json.dumps(payload_obj, separators=(",", ":")).encode("utf-8")

    deliveries: list[WebhookDelivery] = []
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=cfg.webhook_timeout_seconds)

    try:
        for agent in targets:
            if message.author_type == "agent" and consecutive_bots >= max_replies:
                delivery = WebhookDelivery(
                    agent_id=agent.id,
                    message_id=message.id,
                    status="loop_capped",
                    response_code=None,
                    error=f"Skipped: consecutive bot reply limit ({max_replies}) reached in thread",
                )
                db.add(delivery)
                deliveries.append(delivery)
                continue

            headers = {
                "Content-Type": "application/json",
                "X-Nexus-Event": "message.created",
                "X-Nexus-Agent": agent.handle,
            }
            if agent.webhook_secret:
                headers["X-Nexus-Signature"] = sign_payload(agent.webhook_secret, payload_bytes)

            try:
                resp = await client.post(agent.webhook_url, content=payload_bytes, headers=headers)
                ok = 200 <= resp.status_code < 300
                delivery = WebhookDelivery(
                    agent_id=agent.id,
                    message_id=message.id,
                    status="delivered" if ok else "failed",
                    response_code=resp.status_code,
                    error=None if ok else resp.text[:500],
                )
            except Exception as exc:
                delivery = WebhookDelivery(
                    agent_id=agent.id,
                    message_id=message.id,
                    status="failed",
                    response_code=None,
                    error=str(exc)[:500],
                )
            db.add(delivery)
            deliveries.append(delivery)

        await db.commit()
    finally:
        if owns_client:
            await client.aclose()

    return deliveries
