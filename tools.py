"""Tool-Calling per Prompt: Das Modell antwortet mit JSON, der Server übersetzt es ins OpenAI-Format."""
import json
import re
import uuid


def instructions(tools: list[dict], choice) -> str:
    functions = [t["function"] for t in tools]
    rule = "Rufe nur dann eine Funktion auf, wenn es nötig ist. Sonst antworte normal als Text."
    if choice == "required":
        rule = "Du MUSST mindestens eine Funktion aufrufen."
    elif isinstance(choice, dict):
        rule = f"Du MUSST die Funktion {choice['function']['name']} aufrufen."
    return (
        "Dir stehen folgende Funktionen zur Verfügung. Ausgeführt werden sie vom Aufrufer.\n"
        f"{json.dumps(functions, ensure_ascii=False)}\n\n"
        f"{rule}\n"
        "Für Aufrufe antworte AUSSCHLIESSLICH mit JSON in dieser Form, ohne weiteren Text:\n"
        '{"tool_calls": [{"name": "...", "arguments": {...}}]}\n'
        "Erfinde keine Ergebnisse. Sie folgen als Nachricht 'tool'."
    )


def parse(text: str, tools: list[dict]) -> list[dict] | None:
    """Gibt OpenAI-tool_calls zurück oder None, wenn die Antwort normaler Text ist."""
    raw = text.strip()
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, re.S)
    if fence:
        raw = fence.group(1)
    elif not raw.startswith("{"):
        # Einleitungssatz vor dem JSON tolerieren
        start = raw.find('{"tool_calls"')
        if start < 0:
            return None
        raw = raw[start:]
    try:
        data, _ = json.JSONDecoder().raw_decode(raw)
        calls = data["tool_calls"]
        names = {t["function"]["name"] for t in tools}
        if not calls or any(c["name"] not in names or not isinstance(c.get("arguments", {}), dict)
                            for c in calls):
            return None
        return [{"id": f"call_{uuid.uuid4().hex[:24]}", "type": "function",
                 "function": {"name": c["name"],
                              "arguments": json.dumps(c.get("arguments", {}), ensure_ascii=False)}}
                for c in calls]
    except (ValueError, KeyError, TypeError):
        return None
