"""Tool-Calling per Prompt: Das Modell antwortet mit JSON, der Server übersetzt es ins OpenAI-Format."""
import json
import re
import uuid


def instructions(tools: list[dict], choice) -> str:
    functions = [t["function"] for t in tools]
    rule = "Sonst normal als Text antworten."
    if choice == "required":
        rule = "Ein Aufruf ist Pflicht."
    elif isinstance(choice, dict):
        rule = f"Aufruf von {choice['function']['name']} ist Pflicht."
    return (
        f"Funktionen: {json.dumps(functions, ensure_ascii=False, separators=(',', ':'))}\n"
        'Zum Aufrufen nur dieses JSON ausgeben: {"tool_calls":[{"name":"...","arguments":{}}]}\n'
        f"{rule} Ergebnisse folgen als 'tool', nicht erfinden."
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
