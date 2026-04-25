"""
AI Security Proxy — Prisma AIRS + Ollama
Intercepts chat completions, scans prompts/responses via Prisma AIRS,
and forwards clean traffic to Ollama.

Deployment: Backend host 10.160.100.167:8080
Ollama:     10.160.24.247:11434
Frontend:   10.160.50.32

Usage:
  pip install fastapi uvicorn httpx python-dotenv
  uvicorn main:app --host 0.0.0.0 --port 8080
"""

import os
import uuid
import time
import json
import logging
from typing import Optional, AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("airs-proxy")

# ── Config ───────────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://10.160.24.247:11434")
AIRS_API_BASE   = os.getenv("AIRS_API_BASE",   "https://service.api.aisecurity.paloaltonetworks.com")
AIRS_API_KEY    = os.getenv("AIRS_API_KEY",    "")
AIRS_PROFILE    = os.getenv("AIRS_PROFILE",    "default")
AIRS_ENABLED    = os.getenv("AIRS_ENABLED",    "true").lower() == "true"
AIRS_FAIL_OPEN  = os.getenv("AIRS_FAIL_OPEN",  "false").lower() == "true"

# CORS — read from env, fallback to frontend IP
_raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "http://10.160.50.32,http://10.160.50.32:3000,http://10.160.50.32:5173,http://10.160.50.32:80"
)
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

SCAN_ENDPOINT = f"{AIRS_API_BASE}/v1/scan/sync/request"

# ── Models ───────────────────────────────────────────────────────────────────
class ScanResult(BaseModel):
    scanned:    bool
    allowed:    bool
    action:     Optional[str]   = None
    category:   Optional[str]   = None
    threat_name:Optional[str]   = None
    details:    Optional[dict]  = None
    latency_ms: Optional[float] = None
    error:      Optional[str]   = None


# ── Lifespan ─────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=30.0)
    logger.info("Proxy started.")
    logger.info("  Ollama   : %s", OLLAMA_BASE_URL)
    logger.info("  AIRS     : enabled=%s  fail_open=%s  profile=%s",
                AIRS_ENABLED, AIRS_FAIL_OPEN, AIRS_PROFILE)
    logger.info("  CORS     : %s", ALLOWED_ORIGINS)
    yield
    await app.state.http.aclose()
    logger.info("Proxy stopped.")


# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(title="AI Security Proxy", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Prisma AIRS scan ──────────────────────────────────────────────────────────
async def scan_content(
    client: httpx.AsyncClient,
    *,
    prompt:   Optional[str] = None,
    response: Optional[str] = None,
    user:     str           = "anonymous",
    model:    str           = "ollama",
    tr_id:    Optional[str] = None,
) -> ScanResult:

    if not AIRS_ENABLED:
        return ScanResult(scanned=False, allowed=True)

    if not AIRS_API_KEY:
        logger.warning("AIRS_API_KEY not set — skipping scan")
        return ScanResult(scanned=False, allowed=True, error="API key not configured")

    contents = []
    if prompt:
        contents.append({"prompt": prompt})
    if response:
        contents.append({"response": response})
    if not contents:
        return ScanResult(scanned=False, allowed=True)

    payload = {
        "tr_id":      tr_id or str(uuid.uuid4()),
        "ai_profile": {"profile_name": AIRS_PROFILE},
        "metadata":   {"app_user": user, "ai_model": model},
        "contents":   contents,
    }

    t0 = time.monotonic()
    try:
        r = await client.post(
            SCAN_ENDPOINT,
            json=payload,
            headers={
                "Content-Type": "application/json",
                "Accept":       "application/json",
                "x-pan-token":  AIRS_API_KEY,
            },
        )
        latency = (time.monotonic() - t0) * 1000
        r.raise_for_status()
        data    = r.json()
        action  = data.get("action", "allow")
        allowed = action.lower() != "block"

        logger.info("AIRS scan — action=%s  category=%s  latency=%.0fms",
                    action, data.get("category", ""), latency)

        return ScanResult(
            scanned=True,
            allowed=allowed,
            action=action,
            category=data.get("category", ""),
            threat_name=data.get("threat_name"),
            details=data,
            latency_ms=round(latency, 1),
        )

    except httpx.HTTPStatusError as e:
        logger.error("AIRS HTTP error %s: %s", e.response.status_code, e.response.text)
        return ScanResult(scanned=True, allowed=AIRS_FAIL_OPEN,
                          error=f"AIRS HTTP {e.response.status_code}")
    except Exception as e:
        logger.error("AIRS scan exception: %s", e)
        return ScanResult(scanned=True, allowed=AIRS_FAIL_OPEN, error=str(e))


def build_block_response(scan: ScanResult) -> dict:
    return {
        "id":      f"blocked-{uuid.uuid4()}",
        "object":  "chat.completion",
        "created": int(time.time()),
        "model":   "blocked",
        "choices": [{
            "index": 0,
            "message": {
                "role":    "assistant",
                "content": (
                    f"⛔ **Request blocked by AI security policy.**\n\n"
                    f"**Threat category:** `{scan.category or 'unknown'}`\n"
                    f"**Action:** `{scan.action}`\n\n"
                    f"Your request was flagged by Palo Alto Prisma AIRS and has not "
                    f"been forwarded to the AI model."
                ),
            },
            "finish_reason": "stop",
        }],
        "usage":  {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "_airs":  scan.model_dump(),
    }


# ── Health ───────────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {
        "status":        "ok",
        "airs_enabled":  AIRS_ENABLED,
        "airs_profile":  AIRS_PROFILE,
        "ollama_url":    OLLAMA_BASE_URL,
        "allowed_origins": ALLOWED_ORIGINS,
    }


# ── Chat completions ──────────────────────────────────────────────────────────
@app.post("/v1/chat/completions")
@app.post("/api/chat")
async def chat_completions(request: Request):
    client: httpx.AsyncClient = request.app.state.http
    body     = await request.json()
    messages = body.get("messages", [])
    model    = body.get("model", "llama3")
    stream   = body.get("stream", False)
    app_user = request.headers.get("x-app-user", "anonymous")
    tr_id    = str(uuid.uuid4())

    # Extract last user prompt
    user_prompt = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            content = m.get("content", "")
            user_prompt = content if isinstance(content, str) else json.dumps(content)
            break

    logger.info("[%s] PROMPT from %s — model=%s  length=%d",
                tr_id, request.client.host, model, len(user_prompt))

    # 1. Scan prompt
    prompt_scan = await scan_content(
        client, prompt=user_prompt, user=app_user, model=model, tr_id=tr_id
    )

    if not prompt_scan.allowed:
        blocked = build_block_response(prompt_scan)
        blocked["_airs_stage"] = "prompt"
        return JSONResponse(content=blocked, status_code=200)

    # 2. Forward to Ollama
    target_path = request.url.path
    ollama_url  = f"{OLLAMA_BASE_URL}{target_path}"

    if stream:
        return StreamingResponse(
            _stream_with_scan(client, ollama_url, body, app_user, model, tr_id),
            media_type="text/event-stream",
        )

    try:
        resp = await client.post(ollama_url, json=body)
        resp.raise_for_status()
        resp_data = resp.json()
    except httpx.ConnectError:
        raise HTTPException(status_code=502,
            detail=f"Cannot reach Ollama at {OLLAMA_BASE_URL}. "
                   f"Check that Ollama is running on 10.160.24.247:11434 and "
                   f"that the firewall allows TCP 11434 from 10.160.100.167.")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Ollama error: {e}")

    # 3. Scan response
    assistant_text = ""
    choices = resp_data.get("choices", [])
    if choices:
        assistant_text = choices[0].get("message", {}).get("content", "")
    if not assistant_text:
        assistant_text = resp_data.get("message", {}).get("content", "")

    if assistant_text:
        response_scan = await scan_content(
            client, response=assistant_text, user=app_user, model=model, tr_id=tr_id
        )
        if not response_scan.allowed:
            blocked = build_block_response(response_scan)
            blocked["_airs_stage"] = "response"
            return JSONResponse(content=blocked, status_code=200)
        resp_data["_airs_response"] = response_scan.model_dump()

    resp_data["_airs_prompt"]   = prompt_scan.model_dump()
    resp_data["_airs_trace_id"] = tr_id
    return JSONResponse(content=resp_data)


async def _stream_with_scan(
    client: httpx.AsyncClient,
    ollama_url: str,
    body: dict,
    user: str,
    model: str,
    tr_id: str,
) -> AsyncGenerator[bytes, None]:
    full_response = []
    raw_chunks    = []

    try:
        async with client.stream("POST", ollama_url, json=body) as resp:
            async for chunk in resp.aiter_bytes():
                raw_chunks.append(chunk)
                text = chunk.decode("utf-8", errors="ignore")
                for line in text.splitlines():
                    if line.startswith("data: "):
                        try:
                            data  = json.loads(line[6:])
                            delta = (data.get("choices", [{}])[0]
                                         .get("delta", {}).get("content", ""))
                            if delta:
                                full_response.append(delta)
                        except Exception:
                            pass
    except httpx.ConnectError:
        err = json.dumps({"error": f"Cannot reach Ollama at {ollama_url}"})
        yield f"data: {err}\n\n".encode()
        yield b"data: [DONE]\n\n"
        return

    assembled = "".join(full_response)
    if assembled:
        scan = await scan_content(
            client, response=assembled, user=user, model=model, tr_id=tr_id
        )
        if not scan.allowed:
            blocked = build_block_response(scan)
            blocked["_airs_stage"] = "response_stream"
            yield f"data: {json.dumps(blocked)}\n\n".encode()
            yield b"data: [DONE]\n\n"
            return

    for chunk in raw_chunks:
        yield chunk


# ── Passthrough all other Ollama routes ──────────────────────────────────────
@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def passthrough(request: Request, path: str):
    client: httpx.AsyncClient = request.app.state.http
    url  = f"{OLLAMA_BASE_URL}/{path}"
    body = await request.body()
    try:
        resp = await client.request(
            method=request.method,
            url=url,
            content=body,
            headers={k: v for k, v in request.headers.items()
                     if k.lower() not in ("host", "content-length")},
        )
        ct = resp.headers.get("content-type", "")
        if "application/json" in ct:
            return JSONResponse(content=resp.json(), status_code=resp.status_code)
        return StreamingResponse(
            content=resp.aiter_bytes(),
            status_code=resp.status_code,
            media_type=ct,
        )
    except httpx.ConnectError:
        raise HTTPException(status_code=502,
            detail=f"Cannot reach Ollama at {OLLAMA_BASE_URL}")
