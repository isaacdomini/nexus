from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_memory_crud_and_hybrid_search(admin_client: AsyncClient):
    m1 = await admin_client.post(
        "/api/memories",
        json={
            "title": "PostgreSQL pgvector backup policy",
            "content": "Nightly pg_dump backups run at 3 AM ET and store archives on /mnt/data2.",
            "namespace": "infra",
            "tags": ["postgres", "backups"],
        },
    )
    assert m1.status_code == 201
    m1_id = m1.json()["id"]

    m2 = await admin_client.post(
        "/api/memories",
        json={
            "title": "Grocery list",
            "content": "Buy espresso beans, oat milk, and sourdough bread.",
            "namespace": "personal",
            "tags": ["shopping"],
        },
    )
    assert m2.status_code == 201

    # Also post a channel message for unified search
    await admin_client.post(
        "/api/channels/updates/messages",
        json={"content": "Completed postgres backup verification on cdlxs02"},
    )

    # Search memories filtered by namespace & tags
    mem_search = await admin_client.post(
        "/api/memories/search",
        json={"query": "postgres nightly backups", "namespace": "infra", "tags": ["backups"]},
    )
    assert mem_search.status_code == 200
    hits = mem_search.json()["results"]
    assert len(hits) == 1
    assert hits[0]["id"] == m1_id
    assert hits[0]["vector_similarity"] > 0

    # Unified /api/search returns both memory and message
    all_search = await admin_client.get("/api/search", params={"q": "postgres backup", "kind": "all"})
    assert all_search.status_code == 200
    kinds = {h["kind"] for h in all_search.json()["results"]}
    assert "memory" in kinds
    assert "message" in kinds

    # Update & delete memory
    upd = await admin_client.patch(f"/api/memories/{m1_id}", json={"tags": ["postgres", "verified"]})
    assert upd.status_code == 200
    assert "verified" in upd.json()["tags"]

    assert (await admin_client.delete(f"/api/memories/{m1_id}")).status_code == 204
    assert (await admin_client.get(f"/api/memories/{m1_id}")).status_code == 404
