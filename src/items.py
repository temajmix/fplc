from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone

from . import config
from .db import connect, quantile

DECOR_RE = re.compile(r"^[^\wА-Яа-яЁё]+", re.UNICODE)
GEM_RE = re.compile(r"(\d[\d\s]{0,8})\s*(?:гем|gem)", re.IGNORECASE)
WEAPON_ATTRS = (
    "data-f-arifles", "data-f-pistols", "data-f-smgs", "data-f-srifles",
    "data-f-shotguns", "data-f-mguns", "data-f-knives", "data-f-gloves",
)
SKIN_SPLIT_RE = re.compile(r"[\(\[]|\s\+\s|•|★|\|")
EDGE_RE = re.compile(r"^[^\wА-Яа-яЁё]+|[^\wА-Яа-яЁё]+$", re.UNICODE)


def load_active(conn, category_id: int):
    return conn.execute(
        "SELECT * FROM lots WHERE category_id = ? AND active = 1",
        (category_id,),
    ).fetchall()


def _skin_from_title(title: str) -> str:
    right = title.split("|", 1)[1] if "|" in title else title
    skin = SKIN_SPLIT_RE.split(right, maxsplit=1)[0]
    skin = EDGE_RE.sub("", skin).strip()
    return re.sub(r"\s+", " ", skin)


def cs2_groups(rows) -> list[dict]:
    groups: dict[str, dict] = {}
    for row in rows:
        attrs = json.loads(row["attrs_json"] or "{}")
        if attrs.get("data-f-type") == "прочее":
            continue
        skin = _skin_from_title(row["title"] or "")
        if not skin:
            continue
        weapon = next((attrs[key] for key in WEAPON_ATTRS if attrs.get(key)), "")
        weapon = weapon or attrs.get("data-f-other", "прочее")
        if skin.lower() == weapon.lower():
            continue
        quality = attrs.get("data-f-quality", "")
        key = f"{weapon.lower()}|{skin.lower()}|{quality.lower()}"
        group = groups.setdefault(
            key,
            {
                "key": key,
                "title": f"{weapon} | {skin}",
                "quality": quality,
                "prices": [],
                "sellers": set(),
            },
        )
        if row["price"] and row["price"] > 0:
            group["prices"].append(row["price"])
        group["sellers"].add(row["seller_id"] or row["seller_name"])

    result = []
    for group in groups.values():
        prices = group["prices"]
        if len(prices) < 2:
            continue
        result.append({
            "key": group["key"],
            "title": group["title"],
            "quality": group["quality"],
            "lots": len(prices),
            "sellers": len(group["sellers"]),
            "min": min(prices),
            "p25": quantile(prices, 0.25),
            "median": quantile(prices, 0.5),
            "p75": quantile(prices, 0.75),
            "max": max(prices),
        })
    result.sort(key=lambda item: item["lots"], reverse=True)
    return result


def gem_quantity(title: str | None) -> int | None:
    if not title:
        return None
    match = GEM_RE.search(title)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(1))
    return int(digits) if digits else None


def brawl_groups(rows) -> list[dict]:
    groups: dict[int, list[float]] = {}
    for row in rows:
        qty = gem_quantity(row["title"])
        if not qty or not row["price"] or row["price"] <= 0:
            continue
        groups.setdefault(qty, []).append(row["price"] / qty * 100)

    result = []
    for qty, per100 in groups.items():
        if qty < 30 or len(per100) < 20:
            continue
        result.append({
            "quantity": qty,
            "lots": len(per100),
            "min": min(per100),
            "median": quantile(per100, 0.5),
            "max": max(per100),
        })
    result.sort(key=lambda item: item["quantity"])
    return result


def money(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def persist_item_stats(conn, category_id: int, items: list[dict], ts: str) -> None:
    conn.executemany(
        """
        INSERT INTO item_stats (
            ts, category_id, item_key, title, quality, lots, sellers,
            min_price, median, max_price
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                ts, category_id, item["key"], item["title"], item.get("quality", ""),
                item["lots"], item.get("sellers", 0), item["min"], item["median"], item["max"],
            )
            for item in items
        ],
    )
    conn.commit()


def render(cs2: list[dict], brawl: list[dict]) -> str:
    lines = ["# FPLC — индекс товаров", "", f"Сформирован: {datetime.now():%Y-%m-%d %H:%M}", ""]

    lines.append("## CS2: топ позиций по числу лотов")
    lines.append("")
    lines.append("| Позиция | Качество | Лотов | Продавцов | Мин | Медиана | Макс |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for item in cs2[:20]:
        title = item["title"].replace("|", "\\|")[:52]
        quality = (item["quality"] or "—").replace("|", "\\|")[:24]
        lines.append(
            f"| {title} | {quality} | {item['lots']} | {item['sellers']} | "
            f"{money(item['min'])} | {money(item['median'])} | {money(item['max'])} |"
        )
    lines.append("")

    lines.append("## Brawl Stars: цена 100 гемов")
    lines.append("")
    lines.append("| Объём, гемов | Лотов | Мин | Медиана | Макс |")
    lines.append("|---:|---:|---:|---:|---:|")
    for item in brawl:
        lines.append(
            f"| {item['quantity']} | {item['lots']} | {money(item['min'])} | "
            f"{money(item['median'])} | {money(item['max'])} |"
        )
    lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Per-item price index")
    parser.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    parser.add_argument("--persist", action="store_true", help="save item stats history")
    args = parser.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")
    conn = connect()

    cs2_rows = load_active(conn, 1906)
    brawl_rows = load_active(conn, 967)
    cs2 = cs2_groups(cs2_rows)
    brawl = brawl_groups(brawl_rows)

    payload = {"cs2": cs2, "brawl_stars": brawl}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render(cs2, brawl))

    if args.persist:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        persist_item_stats(conn, 1906, cs2, ts)
        brawl_items = [
            {
                "key": f"gems:{item['quantity']}",
                "title": f"{item['quantity']} гемов (цена за 100)",
                "quality": "",
                "lots": item["lots"],
                "sellers": 0,
                "min": item["min"],
                "median": item["median"],
                "max": item["max"],
            }
            for item in brawl
        ]
        persist_item_stats(conn, 967, brawl_items, ts)

    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    (config.REPORTS_DIR / f"items-{stamp}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
