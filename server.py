"""Lokaler OpenAI-kompatibler Server, der das offizielle `claude -p` aufruft."""
import json
import logging
import os
import re
import threading
import secrets
import subprocess
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import tools as toolcalls

MODELS = ["sonnet", "opus", "haiku"]
DEFAULT_MODEL = "sonnet"
SONNET_EFFORT = os.environ.get("SONNET_EFFORT", "low")
DEFAULT_SYSTEM = "Antworte hilfreich und knapp."
# Alles abschalten, was Startzeit und Kontext kostet
LEAN = ["--tools", "", "--strict-mcp-config", "--setting-sources", "",
        "--no-session-persistence", "--disable-slash-commands"]
MAX_PARALLEL = int(os.environ.get("MAX_PARALLEL", "4"))
QUEUE_TIMEOUT = float(os.environ.get("QUEUE_TIMEOUT", "60"))
# Spart Kontext und Hintergrundaufrufe. Ohne Attachments liest "@datei" im Prompt auch keine lokalen Dateien.
LEAN_ENV = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "CLAUDE_CODE_DISABLE_TERMINAL_TITLE": "1",
    "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1",
    "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",
    "CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1",
    "CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION": "false",
}
SLOTS = threading.BoundedSemaphore(MAX_PARALLEL)
KEY = os.environ["LOCAL_API_KEY"]
WARM = os.environ.get("WARM", "1") == "1"
TIMEOUT = 300
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
# Heuristik: das CLI meldet ein erreichtes Limit als Text
LIMIT = re.compile(r"usage limit|rate.?limit|hit your (\w+ )?limit", re.I)
log = logging.getLogger("uvicorn.error")
# Stand seit Serverstart: letzte Limit-Meldung je Fenster und verbrauchte Tokens je Modell
LIMITS, TOKENS = {}, {}
STATS = threading.Lock()


class Pool:
    """Vorgestartete Prozesse, höchstens MAX_PARALLEL. Jeder bedient genau eine Anfrage."""

    def __init__(self):
        self.lock = threading.Lock()
        self.spares = []  # [(cmd, Popen)], ältester zuerst

    def spawn(self, cmd):
        return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                env=child_env(), cwd=tempfile.gettempdir())

    def take(self, cmd):
        with self.lock:
            for i, (other, p) in enumerate(self.spares):
                if other == cmd and p.poll() is None:
                    del self.spares[i]
                    return p
        return self.spawn(cmd)

    def refill(self, cmd):
        if not WARM:
            return
        with self.lock:
            while len(self.spares) >= MAX_PARALLEL:
                stop(self.spares.pop(0)[1])
            try:
                self.spares.append((cmd, self.spawn(cmd)))
            except OSError:
                pass

    def close(self):
        with self.lock:
            spares, self.spares = self.spares, []
        for _, p in spares:
            stop(p)


def child_env():
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "LOCAL_API_KEY")}
    env.update(LEAN_ENV)
    return env


def cli_usage():
    """Ausgabe von `claude -p /usage` (kein Modellaufruf), None wenn das nicht klappt."""
    cmd = ["claude", "-p", "/usage", "--output-format", "json", "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--no-session-persistence"]
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           env=child_env(), cwd=tempfile.gettempdir(), timeout=30)
        result = json.loads(p.stdout)
        return None if result.get("is_error") else result.get("result")
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def stop(p):
    p.kill()
    p.wait()


POOL = Pool()


@asynccontextmanager
async def lifespan(_):
    yield
    POOL.close()


app = FastAPI(title="claude-proxy", version="0.0", lifespan=lifespan)


class Message(BaseModel):
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str | list[dict] | None = None
    tool_calls: list[dict] | None = None
    tool_call_id: str | None = None

    def text(self) -> str:
        if self.content is None:
            return ""
        if isinstance(self.content, str):
            return self.content
        if any(part.get("type") != "text" for part in self.content):
            raise HTTPException(400, "Nur Textinhalte werden unterstützt")
        return "".join(part.get("text", "") for part in self.content)


class Chat(BaseModel, extra="allow"):
    model: str = DEFAULT_MODEL
    messages: list[Message]
    stream: bool = False
    stream_options: dict | None = None
    reasoning_effort: str | None = None
    tools: list[dict] | None = None
    tool_choice: str | dict | None = None


def render(m: Message) -> str:
    """Eine Nachricht als klar abgegrenzter Block. Inhalte können keine Blöcke vortäuschen."""
    text = m.text().replace("</message", "<\\/message")
    if m.tool_calls:
        text += f"\n[Funktionsaufrufe: {json.dumps(m.tool_calls, ensure_ascii=False)}]"
    ref = f" tool_call_id={json.dumps(m.tool_call_id)}" if m.role == "tool" else ""
    return f'<message role="{m.role}"{ref}>\n{text}\n</message>'


def auth(authorization: str = Header("")):
    if not secrets.compare_digest(authorization.encode(), f"Bearer {KEY}".encode()):
        raise HTTPException(401, "Falscher API-Key")


@app.get("/v1/models", dependencies=[Depends(auth)])
def models():
    return {"object": "list", "data": [
        {"id": m, "object": "model", "created": 0, "owned_by": "anthropic"} for m in MODELS]}


@app.get("/v1/usage", dependencies=[Depends(auth)])
def usage():
    with STATS:
        limits = {k: dict(v) for k, v in LIMITS.items()}
        tokens = {k: dict(v) for k, v in TOKENS.items()}
    return {"limits": limits, "tokens_since_start": tokens, "cli_usage": cli_usage()}


@app.post("/v1/chat/completions", dependencies=[Depends(auth)])
def chat(req: Chat):
    if req.model not in MODELS:
        raise HTTPException(404, f"Unbekanntes Modell, erlaubt: {', '.join(MODELS)}")
    if req.model_extra:
        log.warning("Ignorierte Parameter: %s", ", ".join(sorted(req.model_extra)))
    if req.reasoning_effort not in (None, *EFFORTS):
        raise HTTPException(400, f"reasoning_effort: erlaubt sind {', '.join(EFFORTS)}")
    system = "\n\n".join(m.text() for m in req.messages if m.role in ("system", "developer"))
    turns = [m for m in req.messages if m.role in ("user", "assistant", "tool")]
    if not turns:
        raise HTTPException(400, "Keine Nachricht")
    if len(turns) == 1 and turns[0].role == "user":
        prompt = turns[0].text()
    else:
        history = "\n".join(render(m) for m in turns)
        prompt = f"Bisheriger Verlauf. Antworte als assistant auf die letzte Nachricht, ohne Tags.\n{history}"
    tools = req.tools if req.tools and req.tool_choice != "none" else None
    if tools:
        if any(t.get("type") != "function" or "name" not in t.get("function", {}) for t in tools):
            raise HTTPException(400, "Nur Tools vom Typ function werden unterstützt")
        prompt = f"{toolcalls.instructions(tools, req.tool_choice)}\n\n---\n\n{prompt}"

    cmd = ["claude", "-p", "--model", req.model, "--system-prompt", system or DEFAULT_SYSTEM,
           "--input-format", "stream-json", "--output-format", "stream-json",
           "--verbose", "--include-partial-messages", *LEAN]
    effort = req.reasoning_effort or (SONNET_EFFORT if req.model == "sonnet" else None)
    if effort and req.model != "haiku":
        cmd += ["--effort", effort]

    if not SLOTS.acquire(timeout=QUEUE_TIMEOUT):
        raise HTTPException(429, "Warteschlange voll, bitte später erneut versuchen")
    base = {"id": f"chatcmpl-{uuid.uuid4().hex}", "created": int(time.time()), "model": req.model}
    if req.stream:
        include_usage = bool((req.stream_options or {}).get("include_usage"))
        return StreamingResponse(sse(cmd, prompt, base, include_usage, tools, req.tool_choice), media_type="text/event-stream")

    for kind, value in list(answer(cmd, prompt, tools, req.tool_choice)):
        if kind == "error":
            raise HTTPException(429 if LIMIT.search(value) else 502, value)
        if kind == "result":
            text, usage = value
    message, finish = {"role": "assistant", "content": text}, "stop"
    calls = toolcalls.parse(text, tools) if tools else None
    if calls:
        message, finish = {"role": "assistant", "content": None, "tool_calls": calls}, "tool_calls"
    return {**base, "object": "chat.completion", "usage": usage,
            "choices": [{"index": 0, "finish_reason": finish, "message": message}]}


def run(cmd, prompt):
    """Liefert ('delta', text)*, dann ('result', (text, usage)) oder ('error', meldung)."""
    p = timer = None
    try:
        try:
            p = POOL.take(cmd)
            timer = threading.Timer(TIMEOUT, p.kill)
            timer.start()
            message = {"type": "user", "message": {"role": "user", "content": prompt}}
            p.stdin.write(json.dumps(message) + "\n")
            p.stdin.close()
        except OSError as e:
            yield "error", f"claude konnte nicht gestartet werden: {e}"
            return
        for line in p.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "rate_limit_event":
                info = event.get("rate_limit_info", {})
                with STATS:
                    LIMITS[info.get("rateLimitType") or "unknown"] = {**info, "seen_at": int(time.time())}
            elif event.get("type") == "stream_event":
                delta = event["event"].get("delta", {})
                if delta.get("type") == "text_delta":
                    yield "delta", delta["text"]
            elif event.get("type") == "result":
                if event.get("is_error"):
                    yield "error", event.get("result") or "claude fehlgeschlagen"
                    return
                u = event.get("usage", {})
                inp = sum(u.get(k, 0) for k in (
                    "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                out = u.get("output_tokens", 0)
                usage = {"prompt_tokens": inp, "completion_tokens": out, "total_tokens": inp + out}
                with STATS:
                    total = TOKENS.setdefault(cmd[cmd.index("--model") + 1], dict.fromkeys(("requests", *usage), 0))
                    for k, v in {"requests": 1, **usage}.items():
                        total[k] += v
                POOL.refill(cmd)
                yield "result", (event.get("result", ""), usage)
                return
        yield "error", "claude ohne Ergebnis beendet"
    finally:
        if timer:
            timer.cancel()
        if p:
            stop(p)
        SLOTS.release()


def answer(cmd, prompt, tools, choice):
    """Wie run(), wiederholt aber genau einmal, wenn ein Funktionsaufruf misslungen ist."""
    if not tools:
        yield from run(cmd, prompt)
        return
    first = list(run(cmd, prompt))
    kind, value = first[-1]
    if kind == "result":
        text, usage = value
        if toolcalls.invalid(text, toolcalls.parse(text, tools), tools, choice) and SLOTS.acquire(timeout=QUEUE_TIMEOUT):
            log.warning("Funktionsaufruf ungültig, ein neuer Versuch")
            retry = (f"{prompt}\n\nDeine letzte Antwort war kein gültiger Aufruf:\n{text}\n"
                     "Antworte jetzt korrekt, mit allen Pflichtargumenten.")
            kind, value = list(run(cmd, retry))[-1]
            if kind == "result":
                value = (value[0], {k: v + usage.get(k, 0) for k, v in value[1].items()})
    yield kind, value


def sse(cmd, prompt, base, include_usage, tools, choice):
    def chunk(delta, finish=None):
        data = {**base, "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
        return f"data: {json.dumps(data)}\n\n"

    yield chunk({"role": "assistant"})
    for kind, value in answer(cmd, prompt, tools, choice):
        # Mit Tools erst am Ende senden: vorher ist unklar, ob es ein Aufruf wird
        if kind == "delta":
            if not tools:
                yield chunk({"content": value})
        elif kind == "result":
            calls = toolcalls.parse(value[0], tools) if tools else None
            if calls:
                yield chunk({"tool_calls": [{"index": i, **c} for i, c in enumerate(calls)]})
            elif tools:
                yield chunk({"content": value[0]})
            yield chunk({}, "tool_calls" if calls else "stop")
            if include_usage:
                data = {**base, "object": "chat.completion.chunk", "choices": [], "usage": value[1]}
                yield f"data: {json.dumps(data)}\n\n"
        else:
            yield f"data: {json.dumps({'error': {'message': value}})}\n\n"
    yield "data: [DONE]\n\n"
