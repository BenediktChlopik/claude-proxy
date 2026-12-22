# claude-proxy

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

Nach jeder Anfrage wird ein Prozess für die nächste vorgestartet (abschaltbar mit `WARM=0`).
Messen: `LOCAL_API_KEY=... python bench.py`
