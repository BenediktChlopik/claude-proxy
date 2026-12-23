# claude-proxy

Version 0.0

**Inoffizielles Projekt, nicht von Anthropic und nicht von Anthropic unterstützt.** Nur für die eigene Nutzung; prüfe selbst die Nutzungsbedingungen.

Lokaler OpenAI-kompatibler Server, der das offizielle `claude -p` aufruft. Nur für die eigene Nutzung.

## Installation (Arch)

    sudo pacman -S --needed python curl jq openssl
    curl -fsSL https://claude.ai/install.sh | bash
    claude   # anmelden (bezahlter Plan)
    python -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt
    LOCAL_API_KEY=geheim uvicorn server:app --host 127.0.0.1 --port 8000

## systemd (Ordner unter ~/proxy)

    mkdir -p ~/.config/systemd/user ~/.config/claude-proxy
    (umask 077; echo "LOCAL_API_KEY=$(openssl rand -hex 24)" > ~/.config/claude-proxy/env)
    cp claude-proxy.service ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now claude-proxy

## Leistung

Bis zu `MAX_PARALLEL` Anfragen (Standard 4) laufen gleichzeitig, weitere warten bis zu `QUEUE_TIMEOUT` Sekunden (60).
Prozesse werden vorgestartet (abschaltbar mit `WARM=0`).
Messen: `LOCAL_API_KEY=... python bench.py`

## Tool-Calling

`tools`, `tool_choice` und Nachrichten mit Rolle `tool` werden unterstützt. Die Umsetzung erfolgt per Prompt,
nicht über die native Tool-API: Argumente werden nicht gegen das Schema geprüft. Mit Tools wird beim
Streaming erst am Ende gesendet.
