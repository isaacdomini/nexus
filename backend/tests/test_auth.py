from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_is_public(client: AsyncClient):
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"
    assert data["embeddings"]["ready"] is True


@pytest.mark.asyncio
async def test_protected_routes_require_auth(client: AsyncClient):
    assert (await client.get("/api/channels")).status_code == 401
    assert (await client.get("/api/agents")).status_code == 401
    assert (await client.get("/api/memories")).status_code == 401
    assert (await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})).status_code == 401


@pytest.mark.asyncio
async def test_admin_login_logout_flow(client: AsyncClient):
    me_before = await client.get("/api/auth/me")
    assert me_before.status_code == 200
    assert me_before.json()["authenticated"] is False

    bad = await client.post("/api/auth/login", json={"password": "wrong"})
    assert bad.status_code == 401

    ok = await client.post("/api/auth/login", json={"password": "test-admin-pass"})
    assert ok.status_code == 200
    assert ok.json()["kind"] == "admin"

    me_after = await client.get("/api/auth/me")
    assert me_after.json()["authenticated"] is True
    assert me_after.json()["kind"] == "admin"

    out = await client.post("/api/auth/logout")
    assert out.status_code == 200

    me_final = await client.get("/api/auth/me")
    assert me_final.json()["authenticated"] is False


@pytest.mark.asyncio
async def test_token_provisioning_scoping_and_revocation(admin_client: AsyncClient, app_with_db):
    agent_resp = await admin_client.post(
        "/api/agents",
        json={"handle": "linus", "name": "Linus", "provider": "grok"},
    )
    assert agent_resp.status_code == 201
    agent_id = agent_resp.json()["id"]

    tok_resp = await admin_client.post(
        f"/api/agents/{agent_id}/tokens",
        json={"name": "readonly-key", "scopes": ["read"]},
    )
    assert tok_resp.status_code == 201
    tok_data = tok_resp.json()
    raw_token = tok_data["token"]
    assert raw_token.startswith("nx_")
    assert tok_data["token_prefix"] == raw_token[:12]

    # Token list must never expose plaintext token
    list_resp = await admin_client.get(f"/api/agents/{agent_id}/tokens")
    assert list_resp.status_code == 200
    assert "token" not in list_resp.json()[0]

    # Use bearer token on fresh unauthenticated client
    from httpx import ASGITransport

    async with AsyncClient(transport=ASGITransport(app=app_with_db), base_url="http://testserver") as agent_client:
        headers = {"Authorization": f"Bearer {raw_token}"}
        assert (await agent_client.get("/api/channels", headers=headers)).status_code == 200
        # Missing write scope
        assert (
            await agent_client.post("/api/channels/general/messages", json={"content": "hi"}, headers=headers)
        ).status_code == 403
        # Missing admin session
        assert (
            await agent_client.post(f"/api/agents/{agent_id}/tokens", json={"name": "x"}, headers=headers)
        ).status_code == 403

        # Revoke token
        rev = await admin_client.delete(f"/api/tokens/{tok_data['id']}")
        assert rev.status_code == 204
        assert (await agent_client.get("/api/channels", headers=headers)).status_code == 401
