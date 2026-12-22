# PLAN: Lokaler OpenAI-kompatibler Proxy über `claude -p`

## Ziel
Eigene lokale Tools sprechen die OpenAI-API, der Server ruft das offizielle Claude-Code-CLI auf.

## Grenzen
- Kein Auslesen, Kopieren oder Weiterleiten des OAuth-Tokens
- Kein Nachahmen von Claude Code gegenüber der API
- Nur eigene Nutzung, nur `127.0.0.1`
- Voraussetzung: bezahlter Plan, `claude` installiert und angemeldet

## Architektur
OpenAI-Client -> FastAPI (localhost) -> `claude -p` (Subprozess) -> Anthropic

## Schritte
1. **Grundgerüst:** `POST /v1/chat/completions`, lokaler API-Key
   - Fertig, wenn ein OpenAI-Client eine Antwort erhält
2. **Nachrichten:** System-Prompt getrennt übergeben (`--system-prompt`), Textblöcke in `content` unterstützen
   - Fertig, wenn mehrteilige Verläufe korrekt ankommen
3. **Modelle:** `GET /v1/models`, feste Liste erlaubter Aliase
4. **Streaming:** `--output-format stream-json --verbose --include-partial-messages` in SSE übersetzen
   - Fertig, wenn `stream=true` mit dem OpenAI-SDK läuft
5. **Robustheit:** Timeout, maximal 1-2 parallele Prozesse, verständliche Fehler (auch bei erreichtem Limit: 429)
6. **Tests:** Antwortformat mit simuliertem CLI, ein echter Durchlauf von Hand

## Nicht enthalten
Tool-Calls, Bilder, Embeddings, `temperature`, Mehrbenutzerbetrieb

## Risiken
- CLI-Flags und Ausgabeformat können sich ändern
- Jeder Aufruf startet einen Prozess (Latenz) und zählt gegen das Abo-Limit
- Nutzungsbedingungen vor dem Einsatz prüfen; für Apps und Dauerbetrieb einen API-Key verwenden
