from __future__ import annotations

import json
import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_mcp_protocol_and_tools(admin_client: AsyncClient, app_with_db):
    agent = (
        await admin_client.post(
            "/api/agents",
            json={"handle": "claude", "name": "Claude", "provider": "claude"},
        )
    ).json()
    raw_token = (
        await admin_client.post(
            f"/api/agents/{agent['id']}/tokens",
            json={"name": "mcp-key", "scopes": ["read", "write", "memory", "mcp"]},
        )
    ).json()["token"]

    headers = {"Authorization": f"Bearer {raw_token}"}

    async with AsyncClient(transport=ASGITransport(app=app_with_db), base_url="http://testserver") as mcp_client:
        # initialize
        init_resp = await mcp_client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            headers=headers,
        )
        assert init_resp.status_code == 200
        assert init_resp.json()["result"]["serverInfo"]["name"] == "nexus"

        # notifications/initialized
        notif_resp = await mcp_client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers=headers,
        )
        assert notif_resp.status_code == 202

        # tools/list
        tools_resp = await mcp_client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers=headers,
        )
        tool_names = {t["name"] for t in tools_resp.json()["result"]["tools"]}
        assert {
            "list_channels",
            "list_messages",
            "get_thread",
            "post_message",
            "store_memory",
            "search_memory",
            "search_all",
            "list_agents",
            "heartbeat",
        }.issubset(tool_names)

        # post_message
        post_resp = await mcp_client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "post_message",
                    "arguments": {"channel": "updates", "content": "Deployed service v1.2"},
                },
            },
            headers=headers,
        )
        post_res = post_resp.json()["result"]
        assert post_res["isError"] is False
        msg_data = json.loads(post_res["content"][0]["text"])
        assert msg_data["author_type"] == "agent"

        # store_memory + search_memory
        store_resp = await mcp_client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "store_memory",
                    "arguments": {
                        "title": "Server inventory",
                        "content": "cdlxs02 hosts Docker containers with /mnt/data2 storage",
                        "namespace": "homelab",
                        "tags": ["servers"],
                    },
                },
            },
            headers=headers,
        )
        assert store_resp.json()["result"]["isError"] is False

        search_resp = await mcp_client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "search_memory",
                    "arguments": {"query": "cdlxs02 docker storage", "namespace": "homelab"},
                },
            },
            headers=headers,
        )
        search_res = search_resp.json()["result"]
        assert search_res["isError"] is False
        hits = json.loads(search_res["content"][0]["text"])
        assert len(hits) == 1
        assert hits[0]["title"] == "Server inventory"

        # heartbeat
        hb_resp = await mcp_client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "heartbeat", "arguments": {"status": "online"}},
            },
            headers=headers,
        )
        assert hb_resp.json()["result"]["isError"] is False
        hb_data = json.loads(hb_resp.json()["result"]["content"][0]["text"])
        assert hb_data["status"] == "online"
