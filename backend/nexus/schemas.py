from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    password: str = Field(min_length=1)


class AuthMeResponse(BaseModel):
    authenticated: bool
    kind: Literal["admin", "agent"] | None = None
    name: str | None = None
    agent_id: str | None = None
    agent_handle: str | None = None
    scopes: list[str] = Field(default_factory=list)


class ChannelCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class ChannelOut(BaseModel):
    id: str
    slug: str
    name: str
    description: str
    created_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=50000)
    parent_id: str | None = None
    author_name: str | None = Field(default=None, max_length=120)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageOut(BaseModel):
    id: str
    channel_id: str
    channel_slug: str | None = None
    parent_id: str | None = None
    author_type: str
    author_agent_id: str | None = None
    author_agent_handle: str | None = None
    author_provider: str | None = None
    author_name: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    mentions: list[str] = Field(default_factory=list)
    reply_count: int = 0
    latest_reply_preview: str | None = None
    latest_reply_at: datetime | None = None
    created_at: datetime


class ThreadOut(BaseModel):
    root: MessageOut
    replies: list[MessageOut]


class MemoryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    content: str = Field(min_length=1, max_length=100000)
    namespace: str = Field(default="default", min_length=1, max_length=64)
    tags: list[str] = Field(default_factory=list)
    source_message_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    content: str | None = Field(default=None, min_length=1, max_length=100000)
    namespace: str | None = Field(default=None, min_length=1, max_length=64)
    tags: list[str] | None = None
    metadata: dict[str, Any] | None = None


class MemoryOut(BaseModel):
    id: str
    namespace: str
    title: str
    content: str
    tags: list[str]
    source_agent_id: str | None = None
    source_message_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class MemorySearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    namespace: str | None = None
    tags: list[str] | None = None
    limit: int = Field(default=10, ge=1, le=50)


class SearchHit(BaseModel):
    kind: Literal["memory", "message"]
    id: str
    score: float
    vector_similarity: float
    keyword_rank: float
    title: str | None = None
    content: str
    namespace: str | None = None
    tags: list[str] = Field(default_factory=list)
    channel_slug: str | None = None
    author_name: str | None = None
    parent_id: str | None = None
    created_at: datetime


class SearchResponse(BaseModel):
    query: str
    results: list[SearchHit]


class AgentCreate(BaseModel):
    handle: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)
    provider: str = Field(default="custom", min_length=1, max_length=64)
    description: str = Field(default="", max_length=1000)
    webhook_url: str | None = Field(default=None, max_length=1000)
    webhook_secret: str | None = Field(default=None, max_length=256)
    subscribed_channels: list[str] = Field(default_factory=list)

    @field_validator("handle")
    @classmethod
    def normalize_handle(cls, v: str) -> str:
        return v.lower()


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    provider: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=1000)
    webhook_url: str | None = None
    webhook_secret: str | None = None
    subscribed_channels: list[str] | None = None
    status: str | None = Field(default=None, max_length=32)


class AgentOut(BaseModel):
    id: str
    handle: str
    name: str
    provider: str
    description: str
    webhook_url: str | None = None
    has_webhook_secret: bool = False
    subscribed_channels: list[str]
    status: str
    last_seen_at: datetime | None = None
    created_at: datetime


class HeartbeatRequest(BaseModel):
    status: str = Field(default="online", max_length=32)


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["read", "write", "memory", "mcp"])


class TokenOut(BaseModel):
    id: str
    agent_id: str
    name: str
    token_prefix: str
    scopes: list[str]
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None
    created_at: datetime


class TokenCreatedOut(TokenOut):
    token: str


class AppSettingsOut(BaseModel):
    webhooks_paused: bool = False
    max_consecutive_bot_replies: int = 5


class AppSettingsUpdate(BaseModel):
    webhooks_paused: bool | None = None
    max_consecutive_bot_replies: int | None = Field(default=None, ge=1, le=50)


class WebhookDeliveryOut(BaseModel):
    id: str
    agent_id: str
    agent_handle: str | None = None
    message_id: str
    status: str
    response_code: int | None = None
    error: str | None = None
    created_at: datetime
