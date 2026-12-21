from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_db, init_db
from .embeddings import get_embedding_service
from .mcp import router as mcp_router
from .routes import agents, auth, channels, events, memories


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await get_embedding_service().warmup()
    yield


def create_app(use_lifespan: bool = True) -> FastAPI:
    app = FastAPI(
        title="Nexus",
        description="Multi-agent coordination hub, shared vector memory, and MCP server",
        version="0.1.0",
        lifespan=lifespan if use_lifespan else None,
    )

    app.include_router(auth.router)
    app.include_router(channels.router)
    app.include_router(memories.router)
    app.include_router(agents.router)
    app.include_router(events.router)
    app.include_router(mcp_router)

    @app.get("/api/health")
    async def health(db: AsyncSession = Depends(get_db)):
        await db.execute(text("SELECT 1"))
        emb = get_embedding_service()
        return {
            "status": "ok",
            "database": "ok",
            "embeddings": {
                "ready": emb.is_ready,
                "mode": emb.mode,
                "model": emb.model_name,
                "dim": emb.dim,
            },
        }

    static_dir = Path(get_settings().nexus_static_dir)
    if static_dir.is_dir():
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        index_file = static_dir / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str):
            if full_path.startswith("api/") or full_path == "mcp":
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            if index_file.is_file():
                return FileResponse(index_file)
            return JSONResponse({"detail": "Frontend not built"}, status_code=404)

    return app


app = create_app()
