"""Misst Latenz und Tokens. Aufruf: LOCAL_API_KEY=... python bench.py (verbraucht Limit)."""
import json, os, time, urllib.request

body = json.dumps({"messages": [{"role": "user", "content": "Antworte nur mit OK."}]}).encode()
headers = {"Authorization": f"Bearer {os.environ['LOCAL_API_KEY']}", "Content-Type": "application/json"}
for i in range(3):
    start = time.time()
    req = urllib.request.Request("http://127.0.0.1:8000/v1/chat/completions", body, headers)
    usage = json.load(urllib.request.urlopen(req))["usage"]
    print(f"Lauf {i + 1}: {time.time() - start:.1f}s, {usage}")
    time.sleep(3)
