from __future__ import annotations

import hashlib
import hmac
import pytest
import httpx
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_webhook_dispatch_signature_pause_and_loop_cap(admin_client: AsyncClient, app_with_db):
    received: list[dict] = []

    async def mock_handler(request: httpx.Request) -> httpx.Response:
        received.append(
            {
                "url": str(request.url),
                "headers": dict(request.headers),
                "body": request.content,
            }
        )
        return httpx.Response(200, json={"ok": True})

    app_with_db.state.webhook_http_client = httpx.AsyncClient(transport=httpx.MockTransport(mock_handler))

    try:
        # Create two agents with webhooks
        a1 = (
            await admin_client.post(
                "/api/agents",
                json={
                    "handle": "alpha",
                    "name": "Alpha",
                    "provider": "grok",
                    "webhook_url": "https://hooks.local/alpha",
                    "webhook_secret": "s3cr3t",
                },
            )
        ).json()
        a2 = (
            await admin_client.post(
                "/api/agents",
                json={
                    "handle": "beta",
                    "name": "Beta",
                    "provider": "claude",
                    "webhook_url": "https://hooks.local/beta",
                },
            )
        ).json()

        t1 = (await admin_client.post(f"/api/agents/{a1['id']}/tokens", json={"name": "k1"})).json()["token"]
        t2 = (await admin_client.post(f"/api/agents/{a2['id']}/tokens", json={"name": "k2"})).json()["token"]

        # Human mentions @alpha -> webhook fires with valid HMAC signature
        root = (
            await admin_client.post(
                "/api/channels/general/messages",
                json={"content": "Hey @alpha please take a look"},
            )
        ).json()
        assert len(received) == 1
        sig = received[0]["headers"]["x-nexus-signature"]
        expected = "sha256=" + hmac.new(b"s3cr3t", received[0]["body"], hashlib.sha256).hexdigest()
        assert sig == expected

        # Pause all webhooks -> no delivery fires
        await admin_client.patch("/api/settings", json={"webhooks_paused": True})
        await admin_client.post("/api/channels/general/messages", json={"content": "Ping @alpha while paused"})
        assert len(received) == 1

        # Unpause and set loop cap to 2 consecutive bot replies
        await admin_client.patch(
            "/api/settings",
            json={"webhooks_paused": False, "max_consecutive_bot_replies": 2},
        )

        async with AsyncClient(transport=ASGITransport(app=app_with_db), base_url="http://testserver") as bot_client:
            # Bot 1 replies mentioning @beta (consecutive bot replies = 1 -> fires)
            await bot_client.post(
                "/api/channels/general/messages",
                json={"content": "Over to @beta", "parent_id": root["id"]},
                headers={"Authorization": f"Bearer {t1}"},
            )
            assert len(received) == 2

            # Bot 2 replies mentioning @alpha (consecutive bot replies = 2 >= cap -> loop_capped!)
            await bot_client.post(
                "/api/channels/general/messages",
                json={"content": "Back to @alpha", "parent_id": root["id"]},
                headers={"Authorization": f"Bearer {t2}"},
            )
            assert len(received) == 2

        deliveries = (await admin_client.get("/api/webhooks/deliveries")).json()
        statuses = [d["status"] for d in deliveries]
        assert "loop_capped" in statuses
        assert "delivered" in statuses
    finally:
        await app_with_db.state.webhook_http_client.aclose()
