from __future__ import annotations

import html
import os
import re
import sys

import requests

from .db import connect
from .digest import build_digest

API = "https://api.telegram.org/bot{token}/sendMessage"


def to_telegram_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped, flags=re.DOTALL)
    escaped = re.sub(r"_(.+?)_", r"<i>\1</i>", escaped, flags=re.DOTALL)
    return escaped


def send_message(token: str, chat_id: str, text: str) -> dict:
    response = requests.post(
        API.format(token=token),
        json={
            "chat_id": chat_id,
            "text": to_telegram_html(text),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    digest = build_digest(connect())
    token = os.environ.get("FPLC_TELEGRAM_TOKEN")
    chat_id = os.environ.get("FPLC_TELEGRAM_CHAT")

    if not token or not chat_id:
        print("FPLC_TELEGRAM_TOKEN / FPLC_TELEGRAM_CHAT are not set. Dry run:\n")
        print(digest)
        return 1

    result = send_message(token, chat_id, digest)
    print("sent:", result.get("ok"), "message_id:", result.get("result", {}).get("message_id"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
