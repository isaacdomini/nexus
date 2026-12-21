from __future__ import annotations

import pytest
from httpx import AsyncClient

from nexus.webhooks import extract_mentions


def test_extract_mentions():
    assert extract_mentions("Hey @Linus and @claude_bot, check @linus again. email@example.com") == [
        "linus",
        "claude_bot",
    ]


@pytest.mark.asyncio
async def test_default_channels_and_crud(admin_client: AsyncClient):
    resp = await admin_client.get("/api/channels")
    assert resp.status_code == 200
    slugs = [c["slug"] for c in resp.json()]
    assert {"general", "updates", "tasks", "alerts"}.issubset(set(slugs))

    created = await admin_client.post(
        "/api/channels",
        json={"slug": "deployments", "name": "Deployments", "description": "Release feed"},
    )
    assert created.status_code == 201
    assert created.json()["slug"] == "deployments"

    deleted = await admin_client.delete("/api/channels/deployments")
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_messages_and_threads(admin_client: AsyncClient):
    root_resp = await admin_client.post(
        "/api/channels/general/messages",
        json={"content": "Kickoff thread for @linus and @gemini"},
    )
    assert root_resp.status_code == 201
    root = root_resp.json()
    assert root["mentions"] == ["linus", "gemini"]
    assert root["author_type"] == "human"

    reply1 = await admin_client.post(
        "/api/channels/general/messages",
        json={"content": "First reply", "parent_id": root["id"]},
    )
    assert reply1.status_code == 201
    assert reply1.json()["parent_id"] == root["id"]

    # Listing channel messages should only include top-level messages with reply_count=1
    msgs = (await admin_client.get("/api/channels/general/messages")).json()
    assert len(msgs) == 1
    assert msgs[0]["id"] == root["id"]
    assert msgs[0]["reply_count"] == 1
    assert msgs[0]["latest_reply_preview"] == "First reply"

    # Thread endpoint returns root + replies chronologically
    thread = (await admin_client.get(f"/api/messages/{root['id']}/thread")).json()
    assert thread["root"]["id"] == root["id"]
    assert len(thread["replies"]) == 1
    assert thread["replies"][0]["content"] == "First reply"
