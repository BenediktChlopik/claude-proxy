"""Stellt dieselben Aufgaben mit verschiedenem Effort. Verbraucht Limit.

LOCAL_API_KEY=... python compare.py
"""
import json, os, time, urllib.request

TASKS = [
    "Ein Zug fährt 180 km in 1,5 Stunden. Wie weit kommt er in 40 Minuten? Begründe kurz.",
    "Finde den Fehler: def mean(x): return sum(x) / len(x) - 1",
    "Schreibe eine Python-Funktion, die überlappende Intervalle zusammenführt.",
]
headers = {"Authorization": f"Bearer {os.environ['LOCAL_API_KEY']}", "Content-Type": "application/json"}
for task in TASKS:
    for effort in ("low", "high"):
        body = json.dumps({"messages": [{"role": "user", "content": task}], "reasoning_effort": effort}).encode()
        req = urllib.request.Request("http://127.0.0.1:8000/v1/chat/completions", body, headers)
        start = time.time()
        r = json.load(urllib.request.urlopen(req, timeout=400))
        print(f"\n=== {effort} | {time.time() - start:.1f}s | {r['usage']['total_tokens']} Tokens ===\n{task}\n")
        print(r["choices"][0]["message"]["content"])
