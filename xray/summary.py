"""Short architecture summary.

The heuristic version always works and needs no network. If `--llm` is passed and
an API key is present, the same facts are sent to a model and its paragraph is
used instead. A failed call falls back silently.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

FACTS_PER_SECTION = 4


def _facts(data: dict) -> dict:
    files = data["files"]
    stats = data["stats"]

    hubs = sorted(files, key=lambda f: (-f["fan_in"], -f["fan_out"]))[:FACTS_PER_SECTION]
    churn = sorted((f for f in files if f["churn"]), key=lambda f: -f["churn"])[:FACTS_PER_SECTION]
    isolated = [f["id"] for f in files if f["isolated"]][:FACTS_PER_SECTION]

    return {
        "files": stats["files"],
        "edges": stats["edges"],
        "loc": stats["loc"],
        "languages": stats["languages"],
        "cycles": data.get("cycles", []),
        "hubs": [{"path": f["id"], "fan_in": f["fan_in"]} for f in hubs],
        "churn": [{"path": f["id"], "commits": f["churn"]} for f in churn],
        "isolated": isolated,
        "hotspot_count": stats.get("isolated", 0),
    }


def heuristic(data: dict) -> str:
    facts = _facts(data)
    parts: list[str] = []

    languages = ", ".join(
        f"{name} ({count})" for name, count in list(facts["languages"].items())[:4]
    )
    parts.append(
        f"{facts['files']} files, {facts['loc']} lines and {facts['edges']} import edges. "
        f"Languages: {languages or 'none detected'}."
    )

    if facts["hubs"]:
        hubs = ", ".join(f"{item['path']} (in {item['fan_in']})" for item in facts["hubs"])
        parts.append(f"Most imported: {hubs}.")

    if facts["cycles"]:
        parts.append(f"{len(facts['cycles'])} circular group(s) found.")
    else:
        parts.append("No circular imports found.")

    if facts["churn"]:
        churn = ", ".join(f"{item['path']} ({item['commits']})" for item in facts["churn"])
        parts.append(f"Recently busy: {churn}.")

    if facts["isolated"]:
        count = facts["hotspot_count"]
        parts.append(
            f"{count} file{'s' if count != 1 else ''} have no import edges at all, for example "
            + ", ".join(facts["isolated"][:3])
            + "."
        )

    return " ".join(parts)


def _prompt(data: dict) -> str:
    facts = _facts(data)
    return (
        "You are summarising a codebase dependency graph for a developer. "
        "Write four short sentences, plain prose, no bullet points, no hype. "
        "Mention the size, the busiest modules, cycles if any, and churn. "
        "Facts:\n" + json.dumps(facts, indent=2)
    )


def llm_summary(data: dict, timeout: float = 25.0) -> str | None:
    openai_key = os.environ.get("OPENAI_API_KEY")
    openrouter_key = os.environ.get("OPENROUTER_API_KEY")

    if openai_key:
        url = "https://api.openai.com/v1/chat/completions"
        key = openai_key
        model = os.environ.get("XRAY_MODEL", "gpt-4o-mini")
    elif openrouter_key:
        url = "https://openrouter.ai/api/v1/chat/completions"
        key = openrouter_key
        model = os.environ.get("XRAY_MODEL", "openai/gpt-4o-mini")
    else:
        return None

    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "You write terse, factual code review notes."},
            {"role": "user", "content": _prompt(data)},
        ],
        "temperature": 0.2,
        "max_tokens": 220,
    }).encode()

    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "authorization": f"Bearer {key}",
            "content-type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"].strip()
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError):
        return None


def summarize(data: dict, use_llm: bool = False) -> str:
    if use_llm:
        text = llm_summary(data)
        if text:
            return text
    return heuristic(data)
