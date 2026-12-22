"""Lokaler OpenAI-kompatibler Server, der das offizielle `claude -p` aufruft."""
import json
import os
import secrets
import subprocess
import tempfile
import time
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

MODELS = ["sonnet", "opus", "haiku"]
DEFAULT_MODEL = "sonnet"
SONNET_EFFORT = "low"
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
    if req.stream:
        raise HTTPException(400, "Streaming noch nicht unterstützt")

    system = "\n\n".join(m.text() for m in req.messages if m.role in ("system", "developer"))
    turns = [m for m in req.messages if m.role in ("user", "assistant")]
    if not turns:
        raise HTTPException(400, "Keine Nachricht")
    if len(turns) == 1:
        prompt = turns[0].text()
    else:
        prompt = "\n\n".join(f"{m.role}: {m.text()}" for m in turns)

    cmd = ["claude", "-p", "--output-format", "json", "--model", req.model, "--tools", ""]
    if req.model == "sonnet":
        cmd += ["--effort", SONNET_EFFORT]
    if system:
        cmd += ["--system-prompt", system]
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "LOCAL_API_KEY")}

    try:
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                           encoding="utf-8", env=env, cwd=tempfile.gettempdir(), timeout=300)
    except FileNotFoundError:
        raise HTTPException(500, "claude nicht gefunden")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Zeitüberschreitung")
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise HTTPException(502, p.stderr or "claude fehlgeschlagen")
    if out.get("is_error"):
        raise HTTPException(502, out.get("result", "Fehler"))

    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": req.model,
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": out["result"]}}],
    }
