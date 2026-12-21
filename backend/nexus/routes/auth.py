from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import (
    create_session_cookie,
    resolve_principal,
    verify_admin_password,
)
from ..config import get_settings
from ..db import get_db
from ..schemas import AuthMeResponse, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=AuthMeResponse)
async def login(body: LoginRequest, request: Request, response: Response) -> AuthMeResponse:
    if not verify_admin_password(body.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid password")

    settings = get_settings()
    token = create_session_cookie()
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    return AuthMeResponse(
        authenticated=True,
        kind="admin",
        name="Isaac",
        scopes=["read", "write", "memory", "mcp", "admin"],
    )


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    settings = get_settings()
    response.delete_cookie(key=settings.session_cookie_name, path="/")
    return {"ok": True}


@router.get("/me", response_model=AuthMeResponse)
async def me(request: Request, db: AsyncSession = Depends(get_db)) -> AuthMeResponse:
    principal = await resolve_principal(request, db)
    if principal is None:
        return AuthMeResponse(authenticated=False)
    return AuthMeResponse(
        authenticated=True,
        kind=principal.kind,  # type: ignore[arg-type]
        name=principal.name,
        agent_id=principal.agent.id if principal.agent else None,
        agent_handle=principal.agent.handle if principal.agent else None,
        scopes=sorted(principal.scopes),
    )
