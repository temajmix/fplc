from __future__ import annotations

import re
import sqlite3

from .db import quantile
from .parse import Lot

WEAPON_ATTRS = (
    "data-f-arifles", "data-f-pistols", "data-f-smgs", "data-f-srifles",
    "data-f-shotguns", "data-f-mguns", "data-f-knives", "data-f-gloves",
)
SKIN_SPLIT_RE = re.compile(r"[\(\[]|\s\+\s|•|★|\|")
EDGE_RE = re.compile(r"^[^\wА-Яа-яЁё]+|[^\wА-Яа-яЁё]+$", re.UNICODE)


def _int(value) -> int:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else 0


def _ar_label(ar: int) -> str:
    if ar <= 0:
        return "AR ?"
    if ar < 25:
        return "AR 1–24"
    if ar < 35:
        return "AR 25–34"
    if ar < 45:
        return "AR 35–44"
    return "AR 45+"


def _primo_label(primo: int) -> str:
    if primo <= 0:
        return "без примогемов"
    if primo < 5000:
        return "1–4 999 прим."
    if primo < 10000:
        return "5 000–9 999 прим."
    return "10 000+ прим."


def gem_quantity(attrs: dict[str, str]) -> int | None:
    quantity2 = (attrs.get("data-f-quantity2") or "").strip()
    if quantity2.isdigit():
        return int(quantity2)
    match = re.search(r"(\d+)", attrs.get("data-f-quantity") or "")
    if match:
        return int(match.group(1))
    special = (attrs.get("data-f-special") or "").strip()
    if special.isdigit():
        return int(special)
    return None


def gems_segment(lot: Lot) -> tuple[str, str]:
    quantity = gem_quantity(lot.attrs)
    if quantity:
        return f"gems:{quantity}", f"{quantity} гемов"
    return "gems:other", "другой объём"


def cs2_segment(lot: Lot) -> tuple[str, str]:
    attrs = lot.attrs
    if attrs.get("data-f-type") == "прочее":
        return "", ""
    title = lot.title or ""
    right = title.split("|", 1)[1] if "|" in title else title
    skin = SKIN_SPLIT_RE.split(right, maxsplit=1)[0]
    skin = EDGE_RE.sub("", skin).strip()
    if not skin:
        return "", ""
    weapon = next((attrs[key] for key in WEAPON_ATTRS if attrs.get(key)), "")
    weapon = weapon or attrs.get("data-f-other", "прочее")
    if skin.lower() == weapon.lower():
        return "", ""
    quality = attrs.get("data-f-quality", "")
    key = f"{weapon.lower()}|{skin.lower()}|{quality.lower()}"
    return key, f"{weapon} | {skin} ({quality})"


def genshin_segment(lot: Lot) -> tuple[str, str]:
    attrs = lot.attrs
    ar_label = _ar_label(_int(attrs.get("data-f-ar")))
    account_type = attrs.get("data-f-type") or "другой"
    primo_label = _primo_label(_int(attrs.get("data-f-primogems")))
    key = f"ar:{ar_label}|type:{account_type}|primo:{primo_label}"
    return key, f"{ar_label} · {account_type} · {primo_label}"


def roblox_segment(lot: Lot) -> tuple[str, str]:
    title = (lot.title or "").upper()
    voice = "voice" if lot.attrs.get("data-f-voice") == "есть" else "без voice"
    if "НЕ РОССИЯ" in title:
        region = "не РФ"
    elif "РОССИЯ" in title or "РФ" in title:
        region = "РФ"
    elif "ЕВРОП" in title:
        region = "Европа"
    elif "АМЕРИК" in title:
        region = "Америка"
    else:
        region = "микс"
    key = f"voice:{voice}|region:{region}"
    return key, f"{voice} · {region}"


def segment_for(category_id: int, lot: Lot) -> tuple[str, str]:
    if category_id == 1906:
        return cs2_segment(lot)
    if category_id in (967, 972):
        return gems_segment(lot)
    if category_id == 696:
        return genshin_segment(lot)
    if category_id == 401:
        return roblox_segment(lot)
    return "", ""


def save_segment_stats(conn: sqlite3.Connection, category_id: int, lots: list[Lot],
                       ts: str) -> int:
    groups: dict[str, dict] = {}
    for lot in lots:
        if not lot.segment_key:
            continue
        group = groups.setdefault(
            lot.segment_key,
            {
                "label": lot.segment_label,
                "prices": [],
                "sellers": set(),
                "currency": lot.currency,
            },
        )
        if lot.price and lot.price > 0:
            group["prices"].append(lot.price)
        group["sellers"].add(lot.seller_id or lot.seller_name)

    rows = []
    for key, group in groups.items():
        prices = group["prices"]
        if len(prices) < 2:
            continue
        rows.append((
            ts, category_id, key, group["label"], len(prices), len(group["sellers"]),
            min(prices), quantile(prices, 0.25), quantile(prices, 0.5),
            quantile(prices, 0.75), max(prices), group["currency"],
        ))

    conn.executemany(
        """
        INSERT INTO segment_stats (
            ts, category_id, segment_key, label, lots, sellers,
            min_price, p25, median, p75, max_price, currency
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()
    return len(rows)
