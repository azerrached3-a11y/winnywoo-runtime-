"""WinnyWoo Hermes HTTP server.

Thin FastAPI wrapper around Hermes' AIAgent.  Long-running process,
exposes /chat/message + /chat/stream over HTTPS (Caddy in front).
Auth is a shared-secret header that only Railway's gateway knows.

Endpoints:
  GET  /health            — liveness probe
  POST /chat/message      — synchronous turn → {reply, session_id, model}
  POST /chat/stream       — SSE stream of token deltas + final envelope

The Railway gateway forwards user JWT identity in X-WinnyWoo-User-Id,
which we use as Hermes' session_id so per-user memory + tool-call audit
work as expected.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
from typing import Any, AsyncGenerator

from fastapi import FastAPI, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

# Hermes is installed from /app/hermes via `pip install -e`.
# The package exposes AIAgent at the top-level run_agent module.
sys.path.insert(0, "/app/hermes")
from run_agent import AIAgent  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("hermes_server")

PROXY_SECRET = os.getenv("HERMES_PROXY_SECRET", "")
DEFAULT_MODEL = os.getenv("HERMES_DEFAULT_MODEL", "moonshotai/Kimi-K2-Instruct")
DEFAULT_PROVIDER = os.getenv("HERMES_DEFAULT_PROVIDER", "huggingface")

app = FastAPI(
    title="WinnyWoo Hermes",
    description="HTTP wrapper around Hermes' AIAgent for chat orchestration.",
    version="0.1.0",
)


# ── Agent factory: one Agent per session_id, kept warm in memory ───────────
_agent_lock = threading.Lock()
_agents: dict[str, AIAgent] = {}


def _get_agent(session_id: str) -> AIAgent:
    """Return (and cache) the AIAgent for this session id."""
    with _agent_lock:
        a = _agents.get(session_id)
        if a is not None:
            return a
        logger.info("Initialising new Hermes agent for session=%s", session_id)
        try:
            a = AIAgent(
                model=DEFAULT_MODEL,
                provider=DEFAULT_PROVIDER,
                # Hermes auto-loads ~/.hermes/SOUL.md + USER.md + skills dir
            )
            _agents[session_id] = a
            return a
        except Exception:
            logger.exception("AIAgent init failed")
            raise


# ── Auth helper ────────────────────────────────────────────────────────────
def _check_proxy_auth(x_hermes_proxy_auth: str | None) -> None:
    if not PROXY_SECRET:
        # If we deploy without a secret set, bail loudly. Open chat = abuse risk.
        raise HTTPException(503, "HERMES_PROXY_SECRET not configured on this host")
    if x_hermes_proxy_auth != PROXY_SECRET:
        raise HTTPException(401, "bad proxy secret")


# ── Schemas ────────────────────────────────────────────────────────────────
class ChatIn(BaseModel):
    message: str
    session_id: str | None = None
    context: dict[str, Any] | None = None


# ── Routes ─────────────────────────────────────────────────────────────────
@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "winnywoo-hermes",
        "model": DEFAULT_MODEL,
        "provider": DEFAULT_PROVIDER,
        "warm_sessions": len(_agents),
    }


@app.post("/chat/message")
async def chat_message(
    body: ChatIn,
    request: Request,
    x_hermes_proxy_auth: str | None = Header(default=None, alias="X-Hermes-Proxy-Auth"),
    x_winnywoo_user_id: str | None = Header(default=None, alias="X-WinnyWoo-User-Id"),
) -> dict[str, Any]:
    """Single-turn chat. Returns the final assistant reply."""
    _check_proxy_auth(x_hermes_proxy_auth)
    session_id = body.session_id or (x_winnywoo_user_id and f"user:{x_winnywoo_user_id}") or "anon"

    agent = _get_agent(session_id)
    # AIAgent.chat is synchronous; offload so the event loop can keep
    # serving other requests / SSE streams.
    loop = asyncio.get_running_loop()
    try:
        reply = await loop.run_in_executor(None, agent.chat, body.message)
    except Exception as exc:
        logger.exception("Hermes turn failed: %s", exc)
        raise HTTPException(500, f"hermes_turn_failed: {exc}") from exc

    return {
        "reply": reply,
        "session_id": session_id,
        "model": DEFAULT_MODEL,
        "provider": DEFAULT_PROVIDER,
    }


@app.post("/chat/stream")
async def chat_stream(
    body: ChatIn,
    x_hermes_proxy_auth: str | None = Header(default=None, alias="X-Hermes-Proxy-Auth"),
    x_winnywoo_user_id: str | None = Header(default=None, alias="X-WinnyWoo-User-Id"),
) -> StreamingResponse:
    """Token-by-token SSE stream of the assistant reply."""
    _check_proxy_auth(x_hermes_proxy_auth)
    session_id = body.session_id or (x_winnywoo_user_id and f"user:{x_winnywoo_user_id}") or "anon"

    agent = _get_agent(session_id)
    queue: asyncio.Queue[bytes] = asyncio.Queue()

    def _on_delta(text: str) -> None:
        envelope = json.dumps({"type": "token", "text": text})
        # Hermes' callback runs in the worker thread; bridge to the event loop.
        try:
            asyncio.get_event_loop().call_soon_threadsafe(
                queue.put_nowait, f"data: {envelope}\n\n".encode()
            )
        except RuntimeError:
            pass

    async def run_and_drain() -> None:
        loop = asyncio.get_running_loop()
        try:
            reply = await loop.run_in_executor(
                None,
                lambda: agent.chat(body.message, stream_callback=_on_delta),
            )
            final = json.dumps({"type": "done", "reply": reply})
            await queue.put(f"data: {final}\n\n".encode())
        except Exception as exc:
            err = json.dumps({"type": "error", "error": str(exc)})
            await queue.put(f"data: {err}\n\n".encode())
        finally:
            await queue.put(b"")  # sentinel

    async def event_source() -> AsyncGenerator[bytes, None]:
        task = asyncio.create_task(run_and_drain())
        try:
            while True:
                chunk = await queue.get()
                if chunk == b"":
                    break
                yield chunk
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/")
async def root() -> dict[str, Any]:
    return {"ok": True, "service": "winnywoo-hermes", "docs": "/docs"}
