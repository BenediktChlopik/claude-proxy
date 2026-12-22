import json, os, subprocess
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
    assert seen["input"] == "hallo" and seen["cmd"][-2:] == ["--system-prompt", "kurz"]
    assert c.post("/v1/chat/completions", json={**body, "model": "x"}, headers=H).status_code == 404
