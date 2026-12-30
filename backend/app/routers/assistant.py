from __future__ import annotations

import time
from fastapi import APIRouter, HTTPException, Request, Response

from app.services.assistant import ChatRequest, ChatResponse

router = APIRouter(prefix="/api/assistant", tags=["Assistant"])


@router.get("/capabilities")
async def capabilities(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.assistant.capabilities()


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    origin = request.headers.get("origin")
    allowed = request.app.state.settings.cors_origins + [str(request.base_url).rstrip("/")]
    if origin and origin not in allowed:
        raise HTTPException(403, "This origin is not allowed to use the assistant.")
    # A global per-worker bound protects paid requests and queued work, independent of spoofable IP headers.
    now = time.monotonic()
    recent = request.app.state.assistant_requests
    while recent and recent[0] <= now - 60:
        recent.popleft()
    if len(recent) >= 12 or request.app.state.assistant_active >= 2:
        raise HTTPException(429, "Assistant is busy. Please try again in a minute.", headers={"Retry-After": "60"})
    recent.append(now)
    request.app.state.assistant_active += 1
    try:
        return await request.app.state.assistant.answer(body)
    finally:
        request.app.state.assistant_active -= 1
