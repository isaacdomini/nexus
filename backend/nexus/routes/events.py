from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ..auth import Principal, require_scope
from ..events import event_bus

router = APIRouter(tags=["events"])


@router.get("/api/events")
async def stream_events(_: Principal = Depends(require_scope("read"))) -> StreamingResponse:
    return StreamingResponse(
        event_bus.subscribe(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
