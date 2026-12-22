"""Lokaler OpenAI-kompatibler Server, der das offizielle `claude -p` aufruft."""
import json
import os
import threading
import secrets
import subprocess
import tempfile
import time
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

MODELS = ["sonnet", "opus", "haiku"]
DEFAULT_MODEL = "sonnet"
SONNET_EFFORT = "low"
DEFAULT_SYSTEM = "Du bist ein hilfreicher Assistent."
# Alles abschalten, was Startzeit und Kontext kostet
LEAN = ["--tools", "", "--strict-mcp-config", "--setting-sources", "",
        "--no-session-persistence", "--disable-slash-commands"]
SLOTS = threading.BoundedSemaphore(2)
KEY = os.environ["LOCAL_API_KEY"]
app = FastAPI()


class Message(BaseModel):
    role: Literal["system", "developer", "user", "assistant"]
    content: str | list[dict]

    def text(self) -> str:
        if isinstance(self.content, str):
            return self.content
        if any(part.get("type") != "text" for part in self.content):
            raise HTTPException(400, "Nur Textinhalte werden unterstützt")
        return "".join(part.get("text", "") for part in self.content)


class Chat(BaseModel):
    model: str = DEFAULT_MODEL
    messages: list[Message]
    stream: bool = False


def auth(authorization: str = Header("")):
    if not secrets.compare_digest(authorization.encode(), f"Bearer {KEY}".encode()):
        raise HTTPException(401, "Falscher API-Key")


@app.get("/v1/models", dependencies=[Depends(auth)])
def models():
    return {"object": "list", "data": [
        {"id": m, "object": "model", "created": 0, "owned_by": "anthropic"} for m in MODELS]}


@app.post("/v1/chat/completions", dependencies=[Depends(auth)])
def chat(req: Chat):
    if req.model not in MODELS:
        raise HTTPException(404, f"Unbekanntes Modell, erlaubt: {', '.join(MODELS)}")
    system = "\n\n".join(m.text() for m in req.messages if m.role in ("system", "developer"))
    turns = [m for m in req.messages if m.role in ("user", "assistant")]
    if not turns:
        raise HTTPException(400, "Keine Nachricht")
    if len(turns) == 1:
        prompt = turns[0].text()
    else:
        prompt = "\n\n".join(f"{m.role}: {m.text()}" for m in turns)

    system = system or DEFAULT_SYSTEM
    cmd = ["claude", "-p", "--model", req.model, "--system-prompt", system, *LEAN]
    if req.model == "sonnet":
        cmd += ["--effort", SONNET_EFFORT]
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "LOCAL_API_KEY")}
    opts = {"text": True, "encoding": "utf-8", "env": env, "cwd": tempfile.gettempdir()}
    base = {"id": f"chatcmpl-{uuid.uuid4().hex}", "created": int(time.time()), "model": req.model}

    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Zu viele parallele Anfragen")
    if req.stream:
        return StreamingResponse(stream(cmd, prompt, opts, base), media_type="text/event-stream")
    try:
        p = subprocess.run(cmd + ["--output-format", "json"], input=prompt,
                           capture_output=True, timeout=300, **opts)
    except FileNotFoundError:
        raise HTTPException(500, "claude nicht gefunden")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Zeitüberschreitung")
    finally:
        SLOTS.release()
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise HTTPException(502, p.stderr or "claude fehlgeschlagen")
    if out.get("is_error"):
        raise HTTPException(502, out.get("result", "Fehler"))

    return {**base, "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": out["result"]}}]}


def stream(cmd, prompt, opts, base):
    """Übersetzt stream-json von claude in OpenAI-SSE. Gibt den Slot selbst frei."""
    def sse(delta, finish=None):
        chunk = {**base, "object": "chat.completion.chunk",
                 "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
        return f"data: {json.dumps(chunk)}\n\n"

    p = timer = None
    try:
        p = subprocess.Popen(
            cmd + ["--output-format", "stream-json", "--verbose", "--include-partial-messages"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **opts)
        timer = threading.Timer(300, p.kill)
        timer.start()
        p.stdin.write(prompt)
        p.stdin.close()
        yield sse({"role": "assistant"})
        ok = False
        for line in p.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "stream_event":
                delta = event["event"].get("delta", {})
                if delta.get("type") == "text_delta":
                    yield sse({"content": delta["text"]})
            elif event.get("type") == "result":
                ok = not event.get("is_error")
                break
        if ok:
            yield sse({}, "stop")
        else:
            yield f"data: {json.dumps({'error': {'message': 'claude fehlgeschlagen'}})}\n\n"
        yield "data: [DONE]\n\n"
    finally:
        if timer:
            timer.cancel()
        if p:
            p.kill()
            p.wait()
        SLOTS.release()
