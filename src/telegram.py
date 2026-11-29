from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

from . import config
from .db import connect
from .digest import build_digest

ENV_PATH = config.ROOT / ".env"
API_URL = "https://api.telegram.org/bot{token}/{method}"
SITE_URL = config.SITE_URL
STATE_PATH = config.DATA_DIR / "bot_state.json"


def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save_state(offset: int | None = None) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "offset": offset if offset is not None else STATE.get("offset"),
            "pending": {str(key): list(value) for key, value in PENDING.items()},
        }
        STATE_PATH.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception as error:  # noqa: BLE001
        print("state save failed:", error)


STATE = _load_state()
PENDING: dict[int, tuple[str, int, str, str]] = {
    int(key): tuple(value) for key, value in (STATE.get("pending") or {}).items()
}
EDIT_MESSAGE_ID: int | None = None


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
            timeout=40,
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


def _send_new(chat_id, text: str, reply_markup: dict | None = None) -> dict:
    params = {
        "chat_id": chat_id,
        "text": to_telegram_html(text),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        params["reply_markup"] = reply_markup
    return call("sendMessage", **params)


def reply(chat_id, text: str, reply_markup: dict | None = None,
          message_id: int | None = None) -> dict:
    if message_id:
        params = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": to_telegram_html(text),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            params["reply_markup"] = reply_markup
        try:
            return call("editMessageText", **params)
        except SystemExit as error:
            if "message is not modified" in str(error):
                return {}
    return _send_new(chat_id, text, reply_markup)


def send(chat_id, text: str, reply_markup: dict | None = None) -> dict:
    if EDIT_MESSAGE_ID is not None:
        return reply(chat_id, text, reply_markup, EDIT_MESSAGE_ID)
    return _send_new(chat_id, text, reply_markup)


def answer_callback(callback_id: str, text: str | None = None) -> None:
    params = {"callback_query_id": callback_id}
    if text:
        params["text"] = text
    try:
        call("answerCallbackQuery", **params)
    except SystemExit:
        pass


def configure_bot() -> None:
    commands = [
        {"command": "start", "description": "Главное меню"},
        {"command": "market", "description": "Обзор рынка"},
        {"command": "top", "description": "Движения за час"},
        {"command": "check", "description": "Проверить цену"},
        {"command": "calc", "description": "Калькулятор маржи"},
        {"command": "alerts", "description": "Мои алерты"},
        {"command": "site", "description": "Открыть сайт"},
        {"command": "help", "description": "Как пользоваться"},
    ]
    call("setMyCommands", commands=commands)
    call(
        "setMyDescription",
        description="FPLC — индекс цен FunPay: медианы, сегменты и история. "
                    "Проверь свою цену и получай алерты.",
    )
    call(
        "setMyShortDescription",
        short_description="Индекс цен FunPay: проверка, алерты, история.",
    )
    try:
        call(
            "setChatMenuButton",
            menu_button={
                "type": "web_app",
                "text": "Открыть сайт",
                "web_app": {"url": f"{SITE_URL}/"},
            },
        )
    except SystemExit:
        call("setChatMenuButton", menu_button={"type": "commands"})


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
    print("Дальше: python -m src.telegram --run — команды /market /top /check /calc /alerts /help.")


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def _money(value) -> str:
    if value is None:
        return "—"
    return f"{float(value):,.0f}".replace(",", " ")


def _delta(latest, previous) -> float | None:
    if not previous or not previous["median"] or not latest["median"]:
        return None
    return (latest["median"] - previous["median"]) / previous["median"] * 100


def _snapshots(conn, cid: int):
    return conn.execute(
        "SELECT * FROM snapshots WHERE category_id = ? ORDER BY id DESC LIMIT 2",
        (cid,),
    ).fetchall()


def _latest_segments(conn, cid: int, limit: int = 8):
    ts = conn.execute(
        "SELECT MAX(ts) FROM segment_stats WHERE category_id = ?", (cid,)
    ).fetchone()[0]
    if not ts:
        return [], None
    return conn.execute(
        "SELECT * FROM segment_stats WHERE category_id = ? AND ts = ? "
        "ORDER BY lots DESC LIMIT ?",
        (cid, ts, limit),
    ).fetchall(), ts


def _segment_row(conn, cid: int, key: str):
    return conn.execute(
        "SELECT * FROM segment_stats WHERE category_id = ? AND segment_key = ? "
        "ORDER BY ts DESC LIMIT 1",
        (cid, key),
    ).fetchone()


def _slug(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def _resolve_slug(conn, cid: int, slug_value: str) -> str | None:
    for row in conn.execute(
        "SELECT DISTINCT segment_key FROM segment_stats WHERE category_id = ?", (cid,)
    ):
        if _slug(row[0]) == slug_value:
            return row[0]
    return None


def _movers(conn, limit: int = 5) -> list[dict]:
    result: list[dict] = []
    for category in config.CATEGORIES:
        stamps = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT ts FROM segment_stats WHERE category_id = ? "
                "ORDER BY ts DESC LIMIT 2",
                (category.id,),
            )
        ]
        if len(stamps) < 2:
            continue
        latest_ts, previous_ts = stamps
        latest = {
            row["segment_key"]: row
            for row in conn.execute(
                "SELECT * FROM segment_stats WHERE category_id = ? AND ts = ?",
                (category.id, latest_ts),
            )
        }
        previous = {
            row["segment_key"]: row
            for row in conn.execute(
                "SELECT * FROM segment_stats WHERE category_id = ? AND ts = ?",
                (category.id, previous_ts),
            )
        }
        for key, row in latest.items():
            old = previous.get(key)
            if not old or not old["median"] or not row["median"] or row["lots"] < 5:
                continue
            change = (row["median"] - old["median"]) / old["median"] * 100
            if abs(change) < 1:
                continue
            result.append({
                "category": category,
                "key": key,
                "label": row["label"],
                "old": old["median"],
                "new": row["median"],
                "change": change,
            })
    result.sort(key=lambda item: abs(item["change"]), reverse=True)
    return result[:limit]


def _truncate(text: str, limit: int = 42) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _short_label(label: str, limit: int = 38) -> str:
    text = label.split(" (")[0]
    parts = [part.strip() for part in text.split(" · ")]
    result = ""
    for part in parts:
        candidate = f"{result} · {part}" if result else part
        if len(candidate) > limit:
            break
        result = candidate
    result = result or text[:limit].rstrip()
    if len(result) > limit:
        result = result[:limit].rsplit(" ", 1)[0]
    return result


# ---------------------------------------------------------------------------
# Bot screens
# ---------------------------------------------------------------------------

def _welcome(conn, chat_id: int) -> None:
    text = (
        "👋 **FPLC — индекс рынка FunPay**\n\n"
        "Смотрю цены и сегменты публичных лотов: медиана, p25–p75, история.\n\n"
        "**Команды**\n"
        "/market — обзор пяти ниш\n"
        "/top — движения за последний снимок\n"
        "/check — проверить свою цену\n"
        "/calc — калькулятор маржи\n"
        "/alerts — твои алерты\n"
        "/site — открыть сайт\n"
        "/help — как пользоваться\n\n"
        f"Сайт: {SITE_URL}/"
    )
    keyboard = {
        "inline_keyboard": [
            [{"text": "📊 Обзор рынка", "callback_data": "menu:market"},
             {"text": "🔥 Движения", "callback_data": "menu:top"}],
            [{"text": "🔎 Проверить цену", "callback_data": "menu:check"},
             {"text": "🧮 Калькулятор", "callback_data": "menu:calc"}],
            [{"text": "🔔 Мои алерты", "callback_data": "menu:alerts"},
             {"text": "❓ Помощь", "callback_data": "menu:help"}],
            [{"text": "🌐 Открыть сайт", "url": f"{SITE_URL}/"}],
        ]
    }
    send(chat_id, text, keyboard)


def _market(conn, chat_id: int) -> None:
    lines = ["📊 **Рынок FunPay**", ""]
    for category in config.CATEGORIES:
        rows = _snapshots(conn, category.id)
        if not rows:
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        delta = _delta(latest, previous)
        delta_text = "" if delta is None else f" ({delta:+.1f}%)"
        lines.append(
            f"**{category.game}**: {_money(latest['median'])} ₽{delta_text}, "
            f"{latest['lots']} лотов, {latest['sellers']} продавцов"
        )
    buttons = [
        [{"text": category.game, "callback_data": f"cat:{category.id}"}]
        for category in config.CATEGORIES
    ]
    buttons.append([{"text": "🌐 Открыть сайт", "url": f"{SITE_URL}/"}])
    buttons.append([{"text": "⬅️ В меню", "callback_data": "menu:start"}])
    send(chat_id, "\n".join(lines), {"inline_keyboard": buttons})


def _category(conn, chat_id: int, cid: int) -> None:
    category = next((c for c in config.CATEGORIES if c.id == cid), None)
    if not category:
        send(chat_id, "Ниша не найдена.")
        return
    rows = _snapshots(conn, cid)
    if not rows:
        send(chat_id, "По этой нише пока нет данных.")
        return
    latest = rows[0]
    segments, _ts = _latest_segments(conn, cid, limit=8)

    lines = [
        f"📊 **{category.game} / {category.section}**",
        f"Медиана {_money(latest['median'])} ₽ · p25–p75 "
        f"{_money(latest['p25'])}–{_money(latest['p75'])}",
        f"{latest['lots']} лотов · {latest['sellers']} продавцов",
        "",
        "**Топ сегментов**",
    ]
    buttons = []
    for index, item in enumerate(segments, start=1):
        lines.append(
            f"{index}. {_truncate(item['label'], 46)} — "
            f"{_money(item['median'])} ₽ ({item['lots']} лотов)"
        )
        buttons.append([{
            "text": _short_label(item["label"], 38),
            "callback_data": f"seg:{cid}:{_slug(item['segment_key'])}",
        }])
    buttons.append([{"text": "⬅️ К рынку", "callback_data": "menu:market"}])
    send(chat_id, "\n".join(lines), {"inline_keyboard": buttons})


def _segment_view(conn, chat_id: int, cid: int, slug_value: str) -> None:
    key = _resolve_slug(conn, cid, slug_value)
    if not key:
        send(chat_id, "Сегмент не найден.")
        return
    row = _segment_row(conn, cid, key)
    if not row:
        send(chat_id, "Нет данных по сегменту.")
        return
    category = next((c for c in config.CATEGORIES if c.id == cid), None)
    label = row["label"] or key
    text = (
        f"**{label}**\n"
        f"{category.game if category else ''}\n\n"
        f"Медиана: **{_money(row['median'])} ₽**\n"
        f"p25–p75: {_money(row['p25'])}–{_money(row['p75'])} ₽\n"
        f"Лоты: {row['lots']} · продавцы: {row['sellers']}\n\n"
        "Поставить алерт?"
    )
    keyboard = {
        "inline_keyboard": [
            [{"text": "⬇️ Ниже порога", "callback_data": f"dir:{cid}:{slug_value}:below"},
             {"text": "⬆️ Выше порога", "callback_data": f"dir:{cid}:{slug_value}:above"}],
            [{"text": "🌐 Открыть на сайте", "url": f"{SITE_URL}/c/{cid}/s/{slug_value}.html"}],
            [{"text": "⬅️ К нише", "callback_data": f"cat:{cid}"}],
        ]
    }
    send(chat_id, text, keyboard)


def _ask_threshold(conn, chat_id: int, cid: int, slug_value: str, direction: str) -> None:
    key = _resolve_slug(conn, cid, slug_value)
    if not key:
        send(chat_id, "Сегмент не найден.")
        return
    row = _segment_row(conn, cid, key)
    label = row["label"] if row else key
    median = _money(row["median"]) if row else "—"
    PENDING[chat_id] = ("alert", cid, key, direction)
    _save_state()
    word = "ниже" if direction == "below" else "выше"
    send(
        chat_id,
        f"Порог для **{label}**\n"
        f"Сейчас медиана: {median} ₽\n\n"
        f"Напиши цену числом — алерт сработает, когда медиана будет **{word}** порога.",
        {"inline_keyboard": [[
            {"text": "⬅️ Назад", "callback_data": f"seg:{cid}:{slug_value}"},
        ]]},
    )


def _handle_pending(conn, chat_id: int, text: str) -> bool:
    pending = PENDING.get(chat_id)
    if not pending:
        return False
    if text.startswith("/"):
        PENDING.pop(chat_id, None)
        _save_state()
        return False
    kind, cid, key, direction = pending

    if kind == "alert":
        try:
            threshold = float(text.replace(",", "."))
            if threshold <= 0:
                raise ValueError
        except ValueError:
            send(chat_id, "Нужна цена числом, например 4500.")
            return True
        from .alerts import create_alert
        create_alert(conn, str(chat_id), cid, key, direction, threshold)
        PENDING.pop(chat_id, None)
        _save_state()
        row = _segment_row(conn, cid, key)
        label = row["label"] if row else key
        word = "ниже" if direction == "below" else "выше"
        send(
            chat_id,
            f"✅ Алерт создан.\n**{label}**: медиана {word} {_money(threshold)} ₽.\n\n"
            "Проверка — после каждого снимка, не чаще раза в 6 часов. /alerts — список.",
        )
        return True

    if kind == "check":
        try:
            price = float(text.replace(",", "."))
            if price <= 0:
                raise ValueError
        except ValueError:
            send(chat_id, "Нужна цена числом, например 1250.")
            return True
        PENDING.pop(chat_id, None)
        _save_state()
        row = _segment_row(conn, cid, key)
        if not row:
            send(chat_id, "Сегмент не найден.")
            return True
        p25, median, p75 = row["p25"], row["median"], row["p75"]
        if price <= p25:
            title, note = "Дёшево", "Ты ниже p25 — дешевле 75% рынка. Можно поднять цену."
        elif price <= median:
            title, note = "В рынке", "Ты между p25 и медианой — хорошая позиция."
        elif price <= p75:
            title, note = "Выше медианы", "Ты ещё в рынке, но дороже половины продавцов."
        else:
            title, note = "Дорого", "Ты выше p75 — тебя обходят. Смотри дешёвые лоты на сайте."
        diff = (price - median) / median * 100 if median else 0
        send(
            chat_id,
            f"**{title}**\n{note}\n\n"
            f"Твоя цена: {_money(price)} ₽\n"
            f"Медиана: {_money(median)} ₽ · p25 {_money(p25)} · p75 {_money(p75)}\n"
            f"Отклонение: {diff:+.1f}%\n\n"
            f"{config.SITE_URL}/c/{cid}/s/{_slug(key)}.html",
        )
        return True

    if kind == "calc":
        parts = [part for part in re.split(r"[\s,]+", text.strip()) if part]
        try:
            numbers = [float(part.replace(",", ".")) for part in parts]
        except ValueError:
            numbers = []
        if len(numbers) < 2:
            send(chat_id, "Нужно минимум два числа: цена продажи и закупка. Пример: 1200 800 10 4")
            return True
        PENDING.pop(chat_id, None)
        _save_state()
        price, cost = numbers[0], numbers[1]
        commission = numbers[2] if len(numbers) > 2 else 10.0
        tax = numbers[3] if len(numbers) > 3 else 4.0
        fee = price * commission / 100
        tax_amount = (price - fee) * tax / 100
        net = price - fee - tax_amount - cost
        margin = net / price * 100 if price else 0
        send(
            chat_id,
            f"**Маржа**\nЦена: {_money(price)} ₽\nКомиссия: {_money(fee)} ₽\n"
            f"Налог: {_money(tax_amount)} ₽\nЗакупка: {_money(cost)} ₽\n\n"
            f"**Чистая прибыль: {_money(net)} ₽**\n**Маржа: {margin:.1f}%**",
        )
        return True

    return False


def _check_categories(conn, chat_id: int) -> None:
    buttons = [
        [{"text": category.game, "callback_data": f"checkcat:{category.id}"}]
        for category in config.CATEGORIES
    ]
    buttons.append([{"text": "⬅️ В меню", "callback_data": "menu:start"}])
    send(
        chat_id,
        "🔎 Выбери игру для проверки цены:",
        {"inline_keyboard": buttons},
    )


def _check_segments(conn, chat_id: int, cid: int) -> None:
    category = next((item for item in config.CATEGORIES if item.id == cid), None)
    if not category:
        send(chat_id, "Ниша не найдена.")
        return
    segments, _ = _latest_segments(conn, cid, limit=8)
    buttons = [
        [{"text": _short_label(item["label"], 38),
          "callback_data": f"checkseg:{cid}:{_slug(item['segment_key'])}"}]
        for item in segments
    ]
    buttons.append([{"text": "⬅️ Назад", "callback_data": "menu:check"}])
    send(chat_id, f"🔎 **{category.game}** — выбери сегмент:",
         {"inline_keyboard": buttons})


def _ask_check(conn, chat_id: int, cid: int, slug_value: str) -> None:
    key = _resolve_slug(conn, cid, slug_value)
    if not key:
        send(chat_id, "Сегмент не найден.")
        return
    row = _segment_row(conn, cid, key)
    if not row:
        send(chat_id, "Нет данных по сегменту.")
        return
    PENDING[chat_id] = ("check", cid, key, "")
    _save_state()
    send(
        chat_id,
        f"Напиши свою цену числом, ₽.\n\n**{row['label']}**\n"
        f"Сейчас медиана {_money(row['median'])} ₽, p25 {_money(row['p25'])} ₽, "
        f"p75 {_money(row['p75'])} ₽.",
        {"inline_keyboard": [[
            {"text": "⬅️ Назад", "callback_data": f"checkcat:{cid}"},
        ]]},
    )


def _ask_calc(conn, chat_id: int) -> None:
    PENDING[chat_id] = ("calc", 0, "", "")
    _save_state()
    send(
        chat_id,
        "🧮 Напиши через пробел: цена продажи, закупка, комиссия %, налог %.\n\n"
        "Пример: 1200 800 10 4\n"
        "Если комиссию и налог не укажешь — возьму 10% и 4%.",
        {"inline_keyboard": [[
            {"text": "⬅️ В меню", "callback_data": "menu:start"},
        ]]},
    )


def _alerts(conn, chat_id: int) -> None:
    rows = conn.execute(
        "SELECT * FROM alerts WHERE chat_id = ? AND active = 1 ORDER BY id",
        (str(chat_id),),
    ).fetchall()
    if not rows:
        send(
            chat_id,
            "🔔 Алертов пока нет.\n\nОткрой сегмент на сайте и нажми «Алерт в Telegram» "
            f"или выбери нишу: {SITE_URL}/",
            {"inline_keyboard": [
                [{"text": "⬅️ В меню", "callback_data": "menu:start"}],
                [{"text": "Открыть сайт", "url": f"{SITE_URL}/"}],
            ]},
        )
        return
    lines = ["🔔 **Твои алерты**", ""]
    buttons = []
    for row in rows:
        segment = _segment_row(conn, row["category_id"], row["segment_key"])
        label = segment["label"] if segment else row["segment_key"]
        word = "ниже" if row["direction"] == "below" else "выше"
        lines.append(f"#{row['id']} · {_truncate(label, 42)} — {word} {_money(row['threshold'])} ₽")
        buttons.append([{"text": f"🗑 Удалить #{row['id']}", "callback_data": f"del:{row['id']}"}])
    buttons.append([{"text": "⬅️ В меню", "callback_data": "menu:start"}])
    send(chat_id, "\n".join(lines), {"inline_keyboard": buttons})


def _help(conn, chat_id: int) -> None:
    send(
        chat_id,
        "**Как пользоваться**\n\n"
        "1. Открой сайт и выбери нишу.\n"
        "2. Найди свой сегмент: медиана — рынок, p25 — дешёвая треть, p75 — дорогая.\n"
        "3. Если твоя цена выше p75 — тебя обходят. Если ниже p25 — ты демпингуешь.\n"
        "4. Нажми «Алерт в Telegram» и укажи порог.\n\n"
        "**Команды**\n"
        "/market — ниши и медианы\n"
        "/top — движения за снимок\n"
        "/check — проверить свою цену\n"
        "/calc — калькулятор маржи\n"
        "/alerts — мои алерты\n"
        "/site — открыть сайт\n\n"
        f"Сайт: {SITE_URL}/",
        {"inline_keyboard": [[{"text": "⬅️ В меню", "callback_data": "menu:start"}]]},
    )


def _site(conn, chat_id: int) -> None:
    send(
        chat_id,
        "FPLC — индекс цен FunPay. Медианы, сегменты и история.",
        {"inline_keyboard": [
            [{"text": "Открыть сайт", "url": f"{SITE_URL}/"}],
            [{"text": "⬅️ В меню", "callback_data": "menu:start"}],
        ]},
    )


def handle_message(conn, message: dict) -> None:
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        return
    text = (message.get("text") or "").strip()
    is_channel = chat.get("type") == "channel"

    if is_channel and text.split("@")[0] == "/post":
        send(chat_id, build_digest(conn))
        return
    if text.split("@")[0] == "/id":
        send(chat_id, f"chat_id: {chat_id}")
        return
    if text.startswith("/start"):
        payload = text.split(maxsplit=1)[1] if " " in text else ""
        if payload.startswith("alert_"):
            parts = payload.split("_")
            if len(parts) == 3:
                _, cid_text, slug_value = parts
                if cid_text.isdigit():
                    _segment_view(conn, chat_id, int(cid_text), slug_value)
                    return
        _welcome(conn, chat_id)
        return
    if chat_id in PENDING and _handle_pending(conn, chat_id, text):
        return
    if text.split("@")[0] == "/market":
        _market(conn, chat_id)
    elif text.split("@")[0] == "/top":
        _top(conn, chat_id)
    elif text.split("@")[0] == "/check":
        _check_categories(conn, chat_id)
    elif text.split("@")[0] == "/calc":
        _ask_calc(conn, chat_id)
    elif text.split("@")[0] == "/site":
        _site(conn, chat_id)
    elif text.split("@")[0] == "/alerts":
        _alerts(conn, chat_id)
    elif text.split("@")[0] == "/help":
        _help(conn, chat_id)
    else:
        _welcome(conn, chat_id)


def _top(conn, chat_id: int) -> None:
    movers = _movers(conn, limit=5)
    if not movers:
        send(chat_id, "За последний снимок движений больше 1% нет.",
             {"inline_keyboard": [[{"text": "⬅️ В меню", "callback_data": "menu:start"}]]})
        return
    lines = ["🔥 **Движения за последний снимок**", ""]
    buttons = []
    for item in movers:
        arrow = "▲" if item["change"] > 0 else "▼"
        lines.append(
            f"{arrow} {_truncate(item['label'], 40)}: "
            f"{_money(item['old'])} → {_money(item['new'])} ({item['change']:+.1f}%)"
        )
        buttons.append([{
            "text": f"{arrow} {_short_label(item['label'], 34)}",
            "callback_data": f"seg:{item['category'].id}:{_slug(item['key'])}",
        }])
    buttons.append([{"text": "⬅️ В меню", "callback_data": "menu:start"}])
    send(chat_id, "\n".join(lines), {"inline_keyboard": buttons})


def handle_callback(conn, query: dict) -> None:
    global EDIT_MESSAGE_ID
    answer_callback(query["id"])
    message = query.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    data = query.get("data") or ""
    if chat_id is None:
        return
    EDIT_MESSAGE_ID = message.get("message_id")
    try:
        if data == "menu:start":
            _welcome(conn, chat_id)
        elif data == "menu:market":
            _market(conn, chat_id)
        elif data == "menu:top":
            _top(conn, chat_id)
        elif data == "menu:check":
            _check_categories(conn, chat_id)
        elif data == "menu:calc":
            _ask_calc(conn, chat_id)
        elif data == "menu:alerts":
            _alerts(conn, chat_id)
        elif data == "menu:help":
            _help(conn, chat_id)
        elif data.startswith("checkcat:"):
            _check_segments(conn, chat_id, int(data.split(":")[1]))
        elif data.startswith("checkseg:"):
            _, cid, slug_value = data.split(":", 2)
            _ask_check(conn, chat_id, int(cid), slug_value)
        elif data.startswith("cat:"):
            _category(conn, chat_id, int(data.split(":")[1]))
        elif data.startswith("seg:"):
            _, cid, slug_value = data.split(":", 2)
            _segment_view(conn, chat_id, int(cid), slug_value)
        elif data.startswith("dir:"):
            _, cid, slug_value, direction = data.split(":", 3)
            _ask_threshold(conn, chat_id, int(cid), slug_value, direction)
        elif data.startswith("del:"):
            alert_id = int(data.split(":")[1])
            conn.execute(
                "DELETE FROM alerts WHERE id = ? AND chat_id = ?", (alert_id, str(chat_id))
            )
            conn.commit()
            _alerts(conn, chat_id)
    finally:
        EDIT_MESSAGE_ID = None


def handle_membership(conn, payload: dict) -> None:
    chat = payload.get("chat") or {}
    if chat.get("type") != "channel":
        return
    status = (payload.get("new_chat_member") or {}).get("status")
    if status != "administrator":
        return
    chat_id = chat.get("id")
    if not chat_id:
        return
    save_env("FPLC_TELEGRAM_CHAT", str(chat_id))
    try:
        gh = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
        result = subprocess.run(
            [gh, "secret", "set", "FPLC_TELEGRAM_CHAT", "--repo", "temajmix/fplc",
             "--body", str(chat_id)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            print("gh secret set failed:", result.stderr.strip()[:200])
    except Exception as error:  # noqa: BLE001
        print("gh secret set skipped:", error)
    send(chat_id, build_digest(conn))
    send(
        chat_id,
        "✅ FPLC подключён к каналу.\n"
        "Сводка будет приходить каждый час. /help — команды, "
        f"сайт: {SITE_URL}/",
    )


def run_bot() -> None:
    load_env()
    try:
        configure_bot()
        print("bot profile configured")
    except SystemExit as error:
        print("configure failed:", error)
    conn = connect()
    offset = STATE.get("offset")
    print("FPLC bot is running. Commands: /market /top /check /calc /alerts /site /help")
    while True:
        try:
            params = {
                "timeout": 25,
                "allowed_updates": [
                    "message", "callback_query", "channel_post", "my_chat_member",
                ],
            }
            if offset is not None:
                params["offset"] = offset
            updates = call("getUpdates", **params)
        except SystemExit as error:
            print(error)
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            try:
                if "callback_query" in update:
                    handle_callback(conn, update["callback_query"])
                elif "message" in update:
                    handle_message(conn, update["message"])
                elif "channel_post" in update:
                    handle_message(conn, update["channel_post"])
                elif "my_chat_member" in update:
                    handle_membership(conn, update["my_chat_member"])
            except Exception as error:  # noqa: BLE001
                print("handler error:", type(error).__name__, error)
            STATE["offset"] = offset
            _save_state(offset)
        time.sleep(0.3)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    load_env()

    parser = argparse.ArgumentParser(description="FPLC Telegram bot")
    parser.add_argument("--check", action="store_true", help="show bot identity")
    parser.add_argument("--configure", action="store_true", help="set bot commands and description")
    parser.add_argument("--setup", action="store_true", help="print channel setup steps")
    parser.add_argument("--discover", action="store_true", help="list chats from recent updates")
    parser.add_argument("--set-chat", metavar="ID_OR_@USERNAME", help="verify and save chat")
    parser.add_argument("--send", action="store_true", help="post the digest")
    parser.add_argument("--chat", help="override chat for --send")
    parser.add_argument("--run", action="store_true", help="run the interactive bot")
    args = parser.parse_args(argv)

    if args.check:
        me = call("getMe")
        os.environ["FPLC_BOT_USERNAME"] = me.get("username", "")
        save_env("FPLC_BOT_USERNAME", me.get("username", ""))
        print(f"bot: @{me.get('username')} (id {me.get('id')})")
        return 0

    if args.configure:
        configure_bot()
        print("bot profile configured")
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

    print("Dry run. Use --send, --check, --setup, --discover, --set-chat or --run.\n")
    print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
