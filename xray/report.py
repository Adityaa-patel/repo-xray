from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path

TEMPLATE_PATH = Path(__file__).with_name("viewer.html")


def render(data: dict) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    # Inline the graph. Escaping "</" keeps a stray </script> in a source file
    # from terminating the script block early.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (
        template
        .replace("__TITLE__", html.escape(data.get("root", "repo")) )
        .replace("__ROOT_PATH__", html.escape(data.get("root_path", "")))
        .replace("__GENERATED__", generated)
        .replace("__DATA__", payload)
    )
