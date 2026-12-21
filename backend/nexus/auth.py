from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_db
from .models import Agent, AgentToken, utcnow


@dataclass
class Principal:
    kind: str  # "admin" | "agent"
    name: str
    agent: Agent | None = None
    scopes: set[str] = field(default_factory=set)

    @property
    def is_admin(self) -> bool:
        return self.kind == "admin"

    def has_scope(self, scope: str) -> bool:
        return self.is_admin or scope in self.scopes


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_agent_token() -> tuple[str, str, str]:
    raw = f"nx_{secrets.token_urlsafe(32)}"
    prefix = raw[:12]
    digest = hash_token(raw)
    return raw, prefix, digest


def verify_admin_password(password: str) -> bool:
    expected = get_settings().nexus_admin_password
    return hmac.compare_digest(password.encode("utf-8"), expected.encode("utf-8"))


def create_session_cookie() -> str:
    settings = get_settings()
    payload = {
        "sub": "admin",
        "exp": int(time.time()) + settings.session_ttl_seconds,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
    sig = hmac.new(
        settings.nexus_session_secret.encode("utf-8"),
        raw.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{raw}.{sig}"


def verify_session_cookie(cookie_value: str | None) -> bool:
    if not cookie_value or "." not in cookie_value:
        return False
    raw, sig = cookie_value.rsplit(".", 1)
    settings = get_settings()
    expected = hmac.new(
        settings.nexus_session_secret.encode("utf-8"),
        raw.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        payload = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
    except Exception:
        return False
    return payload.get("sub") == "admin" and int(payload.get("exp", 0)) > int(time.time())


async def resolve_principal(request: Request, db: AsyncSession) -> Principal | None:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_token = auth_header[7:].strip()
        if not raw_token:
            return None
        digest = hash_token(raw_token)
        stmt = (
            select(AgentToken, Agent)
            .join(Agent, AgentToken.agent_id == Agent.id)
            .where(AgentToken.token_hash == digest, AgentToken.revoked_at.is_(None))
        )
        row = (await db.execute(stmt)).first()
        if row is None:
            return None
        token_obj, agent = row
        now = utcnow()
        token_obj.last_used_at = now
        agent.last_seen_at = now
        await db.commit()
        return Principal(
            kind="agent",
            name=agent.name,
            agent=agent,
            scopes=set(token_obj.scopes or []),
        )

    cookie_val = request.cookies.get(get_settings().session_cookie_name)
    if verify_session_cookie(cookie_val):
        return Principal(kind="admin", name="Isaac", scopes={"read", "write", "memory", "mcp", "admin"})

    return None


async def get_current_principal(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Principal:
    principal = await resolve_principal(request, db)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return principal


async def require_admin(principal: Principal = Depends(get_current_principal)) -> Principal:
    if not principal.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin session required",
        )
    return principal


def require_scope(scope: str):
    async def _dep(principal: Principal = Depends(get_current_principal)) -> Principal:
        if not principal.has_scope(scope):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required scope: {scope}",
            )
        return principal

    return _dep
