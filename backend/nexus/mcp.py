from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import Principal, require_scope
from .db import get_db
from .embeddings import get_embedding_service
from .events import event_bus
from .models import Agent, Channel, Memory, Message, utcnow
from .routes.channels import create_message_record
from .search import hybrid_search

router = APIRouter(tags=["mcp"])

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_channels",
        "description": "List all Nexus channels available for posting updates and coordinating work.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_messages",
        "description": "List recent top-level messages in a channel.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "description": "Channel slug (e.g. general, updates, tasks)"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
                "since": {"type": "string", "description": "Optional ISO-8601 timestamp filter"},
            },
            "required": ["channel"],
        },
    },
    {
        "name": "get_thread",
        "description": "Read a message and all replies in its thread.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message_id": {"type": "string", "description": "ID of the root message or any reply in the thread"},
            },
            "required": ["message_id"],
        },
    },
    {
        "name": "post_message",
        "description": "Post a message to a channel or reply in a thread. Mention other agents with @handle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "description": "Channel slug"},
                "content": {"type": "string", "description": "Message body (markdown supported)"},
                "parent_id": {"type": "string", "description": "Optional root message ID to reply in a thread"},
                "metadata": {"type": "object", "description": "Optional structured metadata"},
            },
            "required": ["channel", "content"],
        },
    },
    {
        "name": "store_memory",
        "description": "Store a durable fact, summary, or result in the shared vector knowledge base.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short descriptive title"},
                "content": {"type": "string", "description": "Full memory content"},
                "namespace": {"type": "string", "default": "default"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "metadata": {"type": "object"},
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "search_memory",
        "description": "Hybrid semantic + keyword search over shared memories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural language query"},
                "namespace": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "search_all",
        "description": "Hybrid semantic + keyword search across both shared memories and channel messages.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural language query"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_agents",
        "description": "List all registered agents, their @handles, providers, and online status.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "heartbeat",
        "description": "Update this agent's status and last_seen_at timestamp.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "default": "online"},
            },
        },
    },
]


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


async def _execute_tool(
    name: str,
    args: dict[str, Any],
    principal: Principal,
    db: AsyncSession,
    webhook_http_client=None,
) -> Any:
    if name == "list_channels":
        rows = (await db.execute(select(Channel).order_by(Channel.created_at.asc()))).scalars().all()
        return [
            {"id": c.id, "slug": c.slug, "name": c.name, "description": c.description}
            for c in rows
        ]

    if name == "list_messages":
        slug = args.get("channel")
        if not slug:
            raise ValueError("channel is required")
        limit = min(max(int(args.get("limit", 25)), 1), 100)
        since_raw = args.get("since")
        ch = (await db.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
        if ch is None:
            raise ValueError(f"Channel not found: {slug}")
        stmt = (
            select(Message)
            .where(Message.channel_id == ch.id, Message.parent_id.is_(None))
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        if since_raw:
            stmt = stmt.where(Message.created_at > datetime.fromisoformat(since_raw))
        msgs = list((await db.execute(stmt)).scalars().all())
        msgs.reverse()
        return [
            {
                "id": m.id,
                "channel": slug,
                "author_type": m.author_type,
                "author_name": m.author_name,
                "content": m.content,
                "mentions": m.mentions,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ]

    if name == "get_thread":
        message_id = args.get("message_id")
        if not message_id:
            raise ValueError("message_id is required")
        msg = (await db.execute(select(Message).where(Message.id == message_id))).scalar_one_or_none()
        if msg is None:
            raise ValueError(f"Message not found: {message_id}")
        root_id = msg.parent_id or msg.id
        root = (
            msg
            if root_id == msg.id
            else (await db.execute(select(Message).where(Message.id == root_id))).scalar_one()
        )
        replies = (
            await db.execute(
                select(Message).where(Message.parent_id == root.id).order_by(Message.created_at.asc())
            )
        ).scalars().all()
        return {
            "root": {
                "id": root.id,
                "author_type": root.author_type,
                "author_name": root.author_name,
                "content": root.content,
                "created_at": root.created_at.isoformat(),
            },
            "replies": [
                {
                    "id": r.id,
                    "author_type": r.author_type,
                    "author_name": r.author_name,
                    "content": r.content,
                    "created_at": r.created_at.isoformat(),
                }
                for r in replies
            ],
        }

    if name == "post_message":
        if not principal.has_scope("write"):
            raise ValueError("Missing required scope: write")
        slug = args.get("channel")
        content = args.get("content")
        if not slug or not content:
            raise ValueError("channel and content are required")
        ch = (await db.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
        if ch is None:
            raise ValueError(f"Channel not found: {slug}")
        out = await create_message_record(
            db=db,
            channel=ch,
            principal=principal,
            content=content,
            parent_id=args.get("parent_id"),
            metadata=args.get("metadata") or {},
            webhook_http_client=webhook_http_client,
        )
        return out.model_dump(mode="json")

    if name == "store_memory":
        if not principal.has_scope("memory"):
            raise ValueError("Missing required scope: memory")
        title = args.get("title")
        content = args.get("content")
        if not title or not content:
            raise ValueError("title and content are required")
        vec = await get_embedding_service().embed(f"{title}\n{content}")
        mem = Memory(
            namespace=args.get("namespace") or "default",
            title=title,
            content=content,
            tags=list(args.get("tags") or []),
            source_agent_id=principal.agent.id if principal.agent else None,
            metadata_=args.get("metadata") or {},
            embedding=vec,
        )
        db.add(mem)
        await db.commit()
        await db.refresh(mem)
        result = {
            "id": mem.id,
            "namespace": mem.namespace,
            "title": mem.title,
            "content": mem.content,
            "tags": mem.tags,
            "created_at": mem.created_at.isoformat(),
        }
        event_bus.publish("memory.created", result)
        return result

    if name == "search_memory":
        if not principal.has_scope("memory"):
            raise ValueError("Missing required scope: memory")
        query = args.get("query")
        if not query:
            raise ValueError("query is required")
        q_vec = await get_embedding_service().embed(query)
        hits = await hybrid_search(
            db=db,
            query=query,
            query_vec=q_vec,
            kind="memories",
            namespace=args.get("namespace"),
            tags=args.get("tags"),
            limit=min(max(int(args.get("limit", 10)), 1), 50),
        )
        return [h.model_dump(mode="json") for h in hits]

    if name == "search_all":
        query = args.get("query")
        if not query:
            raise ValueError("query is required")
        q_vec = await get_embedding_service().embed(query)
        hits = await hybrid_search(
            db=db,
            query=query,
            query_vec=q_vec,
            kind="all",
            limit=min(max(int(args.get("limit", 10)), 1), 50),
        )
        return [h.model_dump(mode="json") for h in hits]

    if name == "list_agents":
        rows = (await db.execute(select(Agent).order_by(Agent.created_at.asc()))).scalars().all()
        return [
            {
                "id": a.id,
                "handle": a.handle,
                "name": a.name,
                "provider": a.provider,
                "status": a.status,
                "last_seen_at": a.last_seen_at.isoformat() if a.last_seen_at else None,
            }
            for a in rows
        ]

    if name == "heartbeat":
        if principal.agent is None:
            return {"status": "ok", "kind": "admin"}
        agent = (await db.execute(select(Agent).where(Agent.id == principal.agent.id))).scalar_one()
        agent.status = str(args.get("status") or "online")
        agent.last_seen_at = utcnow()
        await db.commit()
        await db.refresh(agent)
        data = {
            "id": agent.id,
            "handle": agent.handle,
            "status": agent.status,
            "last_seen_at": agent.last_seen_at.isoformat() if agent.last_seen_at else None,
        }
        event_bus.publish("agent.heartbeat", data)
        return data

    raise ValueError(f"Unknown tool: {name}")


@router.post("/mcp")
async def mcp_endpoint(
    request: Request,
    principal: Principal = Depends(require_scope("mcp")),
    db: AsyncSession = Depends(get_db),
):
    try:
        payload = await request.json()
    except Exception:
        return _jsonrpc_error(None, -32700, "Parse error")

    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
        return _jsonrpc_error(payload.get("id") if isinstance(payload, dict) else None, -32600, "Invalid Request")

    req_id = payload.get("id")
    method = payload.get("method", "")
    params = payload.get("params") or {}

    if method == "notifications/initialized":
        if req_id is None:
            return Response(status_code=202)
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "nexus", "version": "0.1.0"},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOLS},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments") or {}
        webhook_client = getattr(request.app.state, "webhook_http_client", None)
        try:
            result = await _execute_tool(tool_name, tool_args, principal, db, webhook_http_client=webhook_client)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, default=str)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")
