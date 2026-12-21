from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import Principal, generate_agent_token, require_admin, require_scope
from ..db import get_db
from ..events import event_bus
from ..models import Agent, AgentToken, AppSetting, WebhookDelivery, utcnow
from ..schemas import (
    AgentCreate,
    AgentOut,
    AgentUpdate,
    AppSettingsOut,
    AppSettingsUpdate,
    HeartbeatRequest,
    TokenCreate,
    TokenCreatedOut,
    TokenOut,
    WebhookDeliveryOut,
)
from ..webhooks import get_app_settings

router = APIRouter(tags=["agents"])


def _agent_out(a: Agent) -> AgentOut:
    return AgentOut(
        id=a.id,
        handle=a.handle,
        name=a.name,
        provider=a.provider,
        description=a.description,
        webhook_url=a.webhook_url,
        has_webhook_secret=bool(a.webhook_secret),
        subscribed_channels=list(a.subscribed_channels or []),
        status=a.status,
        last_seen_at=a.last_seen_at,
        created_at=a.created_at,
    )


def _token_out(t: AgentToken) -> TokenOut:
    return TokenOut(
        id=t.id,
        agent_id=t.agent_id,
        name=t.name,
        token_prefix=t.token_prefix,
        scopes=list(t.scopes or []),
        revoked_at=t.revoked_at,
        last_used_at=t.last_used_at,
        created_at=t.created_at,
    )


@router.get("/api/agents", response_model=list[AgentOut])
async def list_agents(
    _: Principal = Depends(require_scope("read")),
    db: AsyncSession = Depends(get_db),
) -> list[AgentOut]:
    rows = (await db.execute(select(Agent).order_by(Agent.created_at.asc()))).scalars().all()
    return [_agent_out(a) for a in rows]


@router.post("/api/agents", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
async def create_agent(
    body: AgentCreate,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AgentOut:
    existing = (await db.execute(select(Agent).where(Agent.handle == body.handle))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Agent handle already exists")
    agent = Agent(
        handle=body.handle,
        name=body.name,
        provider=body.provider,
        description=body.description,
        webhook_url=body.webhook_url or None,
        webhook_secret=body.webhook_secret or None,
        subscribed_channels=body.subscribed_channels,
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    out = _agent_out(agent)
    event_bus.publish("agent.created", out.model_dump(mode="json"))
    return out


@router.patch("/api/agents/{agent_id}", response_model=AgentOut)
async def update_agent(
    agent_id: str,
    body: AgentUpdate,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AgentOut:
    agent = (await db.execute(select(Agent).where(Agent.id == agent_id))).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    if body.name is not None:
        agent.name = body.name
    if body.provider is not None:
        agent.provider = body.provider
    if body.description is not None:
        agent.description = body.description
    if body.webhook_url is not None:
        agent.webhook_url = body.webhook_url or None
    if body.webhook_secret is not None:
        agent.webhook_secret = body.webhook_secret or None
    if body.subscribed_channels is not None:
        agent.subscribed_channels = body.subscribed_channels
    if body.status is not None:
        agent.status = body.status

    await db.commit()
    await db.refresh(agent)
    return _agent_out(agent)


@router.delete("/api/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_agent(
    agent_id: str,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    agent = (await db.execute(select(Agent).where(Agent.id == agent_id))).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    await db.delete(agent)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/api/agents/heartbeat", response_model=AgentOut)
async def agent_heartbeat(
    body: HeartbeatRequest,
    principal: Principal = Depends(require_scope("write")),
    db: AsyncSession = Depends(get_db),
) -> AgentOut:
    if principal.agent is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Heartbeat must be called with an agent Bearer token",
        )
    agent = (await db.execute(select(Agent).where(Agent.id == principal.agent.id))).scalar_one()
    agent.status = body.status
    agent.last_seen_at = utcnow()
    await db.commit()
    await db.refresh(agent)
    out = _agent_out(agent)
    event_bus.publish("agent.heartbeat", out.model_dump(mode="json"))
    return out


@router.get("/api/agents/{agent_id}/tokens", response_model=list[TokenOut])
async def list_agent_tokens(
    agent_id: str,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[TokenOut]:
    rows = (
        await db.execute(
            select(AgentToken).where(AgentToken.agent_id == agent_id).order_by(desc(AgentToken.created_at))
        )
    ).scalars().all()
    return [_token_out(t) for t in rows]


@router.post("/api/agents/{agent_id}/tokens", response_model=TokenCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_agent_token(
    agent_id: str,
    body: TokenCreate,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> TokenCreatedOut:
    agent = (await db.execute(select(Agent).where(Agent.id == agent_id))).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    raw, prefix, digest = generate_agent_token()
    tok = AgentToken(
        agent_id=agent.id,
        name=body.name,
        token_prefix=prefix,
        token_hash=digest,
        scopes=body.scopes,
    )
    db.add(tok)
    await db.commit()
    await db.refresh(tok)
    return TokenCreatedOut(
        **_token_out(tok).model_dump(),
        token=raw,
    )


@router.delete("/api/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def revoke_token(
    token_id: str,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    tok = (await db.execute(select(AgentToken).where(AgentToken.id == token_id))).scalar_one_or_none()
    if tok is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found")
    tok.revoked_at = utcnow()
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/settings", response_model=AppSettingsOut)
async def read_settings(
    _: Principal = Depends(require_scope("read")),
    db: AsyncSession = Depends(get_db),
) -> AppSettingsOut:
    data = await get_app_settings(db)
    return AppSettingsOut(
        webhooks_paused=bool(data.get("webhooks_paused", False)),
        max_consecutive_bot_replies=int(data.get("max_consecutive_bot_replies", 5)),
    )


@router.patch("/api/settings", response_model=AppSettingsOut)
async def update_settings(
    body: AppSettingsUpdate,
    _: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AppSettingsOut:
    updates: dict[str, object] = {}
    if body.webhooks_paused is not None:
        updates["webhooks_paused"] = body.webhooks_paused
    if body.max_consecutive_bot_replies is not None:
        updates["max_consecutive_bot_replies"] = body.max_consecutive_bot_replies

    for key, val in updates.items():
        row = (await db.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
        if row is None:
            db.add(AppSetting(key=key, value=val))
        else:
            row.value = val
    await db.commit()

    data = await get_app_settings(db)
    out = AppSettingsOut(
        webhooks_paused=bool(data.get("webhooks_paused", False)),
        max_consecutive_bot_replies=int(data.get("max_consecutive_bot_replies", 5)),
    )
    event_bus.publish("settings.updated", out.model_dump(mode="json"))
    return out


@router.get("/api/webhooks/deliveries", response_model=list[WebhookDeliveryOut])
async def list_webhook_deliveries(
    limit: int = Query(default=50, ge=1, le=200),
    _: Principal = Depends(require_scope("read")),
    db: AsyncSession = Depends(get_db),
) -> list[WebhookDeliveryOut]:
    rows = (
        await db.execute(
            select(WebhookDelivery, Agent.handle)
            .join(Agent, WebhookDelivery.agent_id == Agent.id)
            .order_by(desc(WebhookDelivery.created_at))
            .limit(limit)
        )
    ).all()
    return [
        WebhookDeliveryOut(
            id=d.id,
            agent_id=d.agent_id,
            agent_handle=handle,
            message_id=d.message_id,
            status=d.status,
            response_code=d.response_code,
            error=d.error,
            created_at=d.created_at,
        )
        for d, handle in rows
    ]
