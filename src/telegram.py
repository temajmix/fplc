from __future__ import annotations

import argparse
import html
import os
import re
import sys
import time
from pathlib import Path

import requests

from . import config
from .db import connect
from .digest import build_digest

ENV_PATH = config.ROOT / ".env"
API_URL = "https://api.telegram.org/bot{token}/{method}"


def load_env(path: Path = ENV_PATH) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def save_env(key: str, value: str) -> None:
    lines: list[str] = []
    found = False
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
            if raw.strip().startswith(key + "="):
                lines.append(f"{key}={value}")
                found = True
            else:
                lines.append(raw)
    if not found:
        lines.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def token() -> str:
    value = os.environ.get("FPLC_TELEGRAM_TOKEN", "").strip()
    if not value:
        raise SystemExit("FPLC_TELEGRAM_TOKEN is not set. Put it in A:\\FPLC\\.env")
    return value


def call(method: str, **params):
    try:
        response = requests.post(
            API_URL.format(token=token(), method=method),
            json=params,
            timeout=35,
        )
        data = response.json()
    except Exception as error:  # noqa: BLE001
        raise SystemExit(f"Telegram request failed: {type(error).__name__}") from error
    if not data.get("ok"):
        raise SystemExit(f"{method}: {data.get('description', 'unknown error')}")
    return data["result"]


def to_telegram_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped, flags=re.DOTALL)
    escaped = re.sub(r"_(.+?)_", r"<i>\1</i>", escaped, flags=re.DOTALL)
    return escaped


def send(chat_id, text: str) -> dict:
    return call(
        "sendMessage",
        chat_id=chat_id,
        text=to_telegram_html(text),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


def discover_chats() -> dict[int, tuple]:
    updates = call("getUpdates", timeout=0)
    found: dict[int, tuple] = {}
    for update in updates:
        for key in ("message", "channel_post", "my_chat_member", "edited_message"):
            payload = update.get(key)
            if not payload:
                continue
            chat = payload.get("chat")
            if not chat:
                continue
            chat_id = chat.get("id")
            if chat_id and chat_id not in found:
                found[chat_id] = (
                    chat.get("type"),
                    chat.get("title") or chat.get("first_name") or "—",
                    chat.get("username"),
                )
    return found


def discover() -> None:
    found = discover_chats()
    if not found:
        print("Ничего не найдено. Добавь бота в канал как администратора, "
              "напиши любое сообщение в канал и запусти --discover снова.")
        return
    for chat_id, (chat_type, title, username) in found.items():
        handle = f" @{username}" if username else ""
        print(f"{chat_id}\t{chat_type}\t{title}{handle}")


def set_chat(value: str) -> None:
    chat = call("getChat", chat_id=value)
    chat_id = chat["id"]
    save_env("FPLC_TELEGRAM_CHAT", str(chat_id))
    title = chat.get("title") or chat.get("username") or chat_id
    print(f"saved chat: {chat_id} ({title})")


def setup_help() -> None:
    print("1. Открой ссылку и добавь бота в канал:")
    print("   https://t.me/FunPayExtAnalyticBot?startchannel=true")
    print("2. В настройках канала включи боту право «Публикация сообщений».")
    print("3. Напиши любое сообщение в канал (или перешли его боту).")
    print("4. Запусти: python -m src.telegram --discover")
    print("5. Привяжи канал: python -m src.telegram --set-chat <chat_id>")
    print("6. Опубликуй дайджест: python -m src.telegram --send")
    print("Дальше: python -m src.telegram --run — бот слушает /id и /post.")


def run_bot() -> None:
    chat_id = os.environ.get("FPLC_TELEGRAM_CHAT")
    print("Bot is running. Commands in the channel: /id, /post.")
    offset = None
    while True:
        try:
            updates = call("getUpdates", offset=offset, timeout=20)
        except SystemExit as error:
            print(error)
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            payload = update.get("message") or update.get("channel_post")
            if not payload:
                continue
            text = (payload.get("text") or "").strip()
            current_chat = payload["chat"]["id"]
            if text == "/id":
                call("sendMessage", chat_id=current_chat, text=f"chat_id: {current_chat}")
            elif text in ("/post", f"/post@{os.environ.get('FPLC_BOT_USERNAME', '')}"):
                send(current_chat, build_digest(connect()))
            elif text.startswith("/start"):
                call(
                    "sendMessage",
                    chat_id=current_chat,
                    text="FPLC: /id — узнать chat_id, /post — опубликовать дайджест.",
                )
        time.sleep(1)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    load_env()

    parser = argparse.ArgumentParser(description="FPLC Telegram publisher")
    parser.add_argument("--check", action="store_true", help="show bot identity")
    parser.add_argument("--setup", action="store_true", help="print channel setup steps")
    parser.add_argument("--discover", action="store_true", help="list chats from recent updates")
    parser.add_argument("--set-chat", metavar="ID_OR_@USERNAME", help="verify and save chat")
    parser.add_argument("--send", action="store_true", help="post the digest")
    parser.add_argument("--chat", help="override chat for --send")
    parser.add_argument("--run", action="store_true", help="poll for /id and /post commands")
    args = parser.parse_args(argv)

    if args.check:
        me = call("getMe")
        os.environ["FPLC_BOT_USERNAME"] = me.get("username", "")
        save_env("FPLC_BOT_USERNAME", me.get("username", ""))
        print(f"bot: @{me.get('username')} (id {me.get('id')})")
        return 0

    if args.setup:
        setup_help()
        return 0

    if args.discover:
        discover()
        return 0

    if args.set_chat:
        set_chat(args.set_chat)
        return 0

    if args.run:
        run_bot()
        return 0

    digest = build_digest(connect())
    chat_id = args.chat or os.environ.get("FPLC_TELEGRAM_CHAT")

    if args.send:
        if not chat_id:
            found = discover_chats()
            channels = [
                chat_id
                for chat_id, (chat_type, _, _) in found.items()
                if chat_type == "channel"
            ]
            if len(channels) == 1:
                chat_id = channels[0]
                save_env("FPLC_TELEGRAM_CHAT", str(chat_id))
                print(f"auto-selected channel: {chat_id}")
            else:
                print("Chat is not set. Run --setup, add the bot to the channel, "
                      "then --discover and --set-chat <id>.")
                return 1
        result = send(chat_id, digest)
        print("sent:", result.get("message_id"), "to", result.get("chat", {}).get("title") or chat_id)
        return 0

    print("Dry run. Use --send, --check, --discover, --set-chat or --run.\n")
    print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
