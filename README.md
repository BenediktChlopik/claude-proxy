# claude-proxy

Lokaler, OpenAI-kompatibler Server, der das offizielle CLI `claude -p` aufruft. Version 0.0.

**Inoffizielles Projekt, nicht von Anthropic und nicht von Anthropic unterstützt.** Nur für die eigene Nutzung;
prüfe selbst die [Nutzungsbedingungen](https://code.claude.com/docs/en/legal-and-compliance).

> Status: experimentell. Die Tests laufen gegen ein simuliertes CLI; der Betrieb mit echtem Claude ist nicht verifiziert.

## Voraussetzungen

Linux, Python 3.10+, installiertes und angemeldetes [Claude Code](https://code.claude.com) (bezahlter Plan oder Console-Konto).
`ANTHROPIC_API_KEY` wird bewusst nicht an das CLI weitergegeben.

## Installation (Arch)

    sudo pacman -S --needed python git curl openssl
    curl -fsSL https://claude.ai/install.sh | bash
    claude   # anmelden

    git clone https://github.com/BenediktChlopik/claude-proxy ~/proxy
    cd ~/proxy
    python -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt
    LOCAL_API_KEY=geheim uvicorn server:app --host 127.0.0.1 --port 8000

## Nutzung

Base-URL `http://127.0.0.1:8000/v1`, API-Key = `LOCAL_API_KEY`, Modelle `sonnet`, `opus`, `haiku`.

    curl http://127.0.0.1:8000/v1/chat/completions \
      -H "Authorization: Bearer geheim" -H "Content-Type: application/json" \
      -d '{"messages":[{"role":"user","content":"Hallo"}]}'

Den Server nur an `127.0.0.1` binden.

## Verbrauch

    curl http://127.0.0.1:8000/v1/usage -H "Authorization: Bearer geheim"

- `cli_usage`: Ausgabe von `claude -p /usage` (Text des CLI, kostet keine Tokens).
- `limits`: letzte Limit-Meldung des CLI je Fenster (`status`, `resetsAt`, teils `utilization` von 0 bis 1). Leer bis zur ersten Meldung.
- `tokens_since_start`: Anfragen und Tokens je Modell seit Serverstart, nur über diese Proxy.

## Konfiguration (Umgebungsvariablen)

| Variable | Standard | Bedeutung |
|---|---|---|
| `LOCAL_API_KEY` | Pflicht | Schlüssel für diesen Server |
| `SONNET_EFFORT` | `low` | Standard-Effort für Sonnet |
| `MAX_PARALLEL` | `4` | gleichzeitige Anfragen |
| `QUEUE_TIMEOUT` | `60` | Wartezeit in Sekunden, danach 429 |
| `WARM` | `1` | Prozesse vorstarten |

## Funktionsumfang

Unterstützt: `/v1/models`, `/v1/usage`, `/v1/chat/completions`, Streaming (`include_usage`), `reasoning_effort`, Tool-Calling.

Einschränkungen:
- Tool-Calling ist per Prompt nachgebildet. Bei ungültigem Aufruf gibt es genau einen neuen Versuch; Typen werden nicht geprüft.
- Mit Tools wird beim Streaming erst am Ende gesendet.
- Nur Text. Keine Bilder, Embeddings, `/v1/responses` oder `/v1/completions`.
- `temperature`, `max_tokens` und andere Parameter werden ignoriert (Warnung im Log).
- Der Verlauf geht als ein Text an das CLI.
- Ein erreichtes Limit wird anhand des Fehlertexts als 429 erkannt (Heuristik).

## systemd-Dienst

Erwartet das Repository unter `~/proxy`.

    mkdir -p ~/.config/systemd/user ~/.config/claude-proxy
    (umask 077; echo "LOCAL_API_KEY=$(openssl rand -hex 24)" > ~/.config/claude-proxy/env)
    cp claude-proxy.service ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now claude-proxy

## Entwicklung

    pip install -r requirements-dev.txt
    python -m pytest -q

`bench.py` misst Dauer und Tokens, `compare.py` vergleicht Effort-Stufen. Beide verbrauchen Limit.

## Lizenz

[The Unlicense](LICENSE.txt)
