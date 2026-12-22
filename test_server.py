import json, os, subprocess, sys
os.environ["LOCAL_API_KEY"] = "test"
from fastapi.testclient import TestClient
import server

c = TestClient(server.app)
H = {"Authorization": "Bearer test"}

def test_all(monkeypatch):
    seen = {}
    def fake(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": "hi"}), "")
    monkeypatch.setattr(server.subprocess, "run", fake)
    assert c.get("/v1/models").status_code == 401
    assert c.get("/v1/models", headers=H).status_code == 200
    body = {"model": "sonnet", "messages": [
        {"role": "system", "content": "kurz"},
        {"role": "user", "content": [{"type": "text", "text": "hallo"}]}]}
    r = c.post("/v1/chat/completions", json=body, headers=H)
    assert r.json()["choices"][0]["message"]["content"] == "hi"
    assert seen["input"] == "hallo" and "kurz" in seen["cmd"]
    assert c.post("/v1/chat/completions", json={**body, "model": "x"}, headers=H).status_code == 404

def test_stream(monkeypatch):
    lines = [{"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "hi"}}},
             {"type": "result", "is_error": False}]
    real = subprocess.Popen
    script = "import sys; sys.stdin.read(); print(sys.argv[1])"
    out = "\n".join(map(json.dumps, lines))
    monkeypatch.setattr(server.subprocess, "Popen",
                        lambda cmd, **kw: real([sys.executable, "-c", script, out], **kw))
    body = {"stream": True, "messages": [{"role": "user", "content": "x"}]}
    for _ in range(3):  # Slots müssen wieder frei werden
        r = c.post("/v1/chat/completions", json=body, headers=H)
        assert '"content": "hi"' in r.text and r.text.endswith("data: [DONE]\n\n")
