from __future__ import annotations

import argparse
import sys
from datetime import datetime

from . import config
from .db import connect

MAX_TITLE = 64


def money(value: float | None, currency: str = "") -> str:
    if value is None:
        return "—"
    suffix = f" {currency}" if currency else ""
    return f"{value:.2f}{suffix}"


def clean_cell(text: str | None, limit: int = MAX_TITLE) -> str:
    if not text:
        return "—"
    text = text.replace("|", "\\|").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_report(conn, categories) -> str:
    lines: list[str] = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines.append("# FPLC — снимок рынка")
    lines.append("")
    lines.append(f"Сформирован: {now}")
    lines.append("")
    lines.append("| Игра / раздел | Лоты | Продавцы | Медиана | p25–p75 | Сток | Новые | Ушли | Δ медианы |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")

    details: list[tuple] = []
    for category in categories:
        rows = conn.execute(
            "SELECT * FROM snapshots WHERE category_id = ? ORDER BY id DESC LIMIT 2",
            (category.id,),
        ).fetchall()
        if not rows:
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None

        delta = "—"
        if previous and previous["median"] and latest["median"]:
            pct = (latest["median"] - previous["median"]) / previous["median"] * 100
            delta = f"{pct:+.1f}%"

        currency = latest["currency"] or ""
        lines.append(
            f"| {category.game} / {category.section} | {latest['lots']} | "
            f"{latest['sellers']} | {money(latest['median'], currency)} | "
            f"{money(latest['p25'])} – {money(latest['p75'])} | "
            f"{latest['total_qty']} | {latest['new_lots']} | {latest['gone_lots']} | {delta} |"
        )
        details.append((category, latest))

    lines.append("")
    lines.append("## Движения цен")
    lines.append("")

    for category, latest in details:
        movers = conn.execute(
            """
            SELECT e.event, e.old_price, e.new_price, l.title, l.seller_name
            FROM lot_events e
            LEFT JOIN lots l
              ON l.category_id = e.category_id AND l.offer_id = e.offer_id
            WHERE e.category_id = ? AND e.ts = ? AND e.event IN ('up', 'down')
            ORDER BY ABS(COALESCE(e.new_price, 0) - COALESCE(e.old_price, 0)) DESC
            LIMIT 5
            """,
            (category.id, latest["ts"]),
        ).fetchall()

        lines.append(f"### {category.game} / {category.section}")
        if not movers:
            lines.append("")
            lines.append("_Изменений цен между снимками нет._")
            lines.append("")
            continue

        lines.append("")
        lines.append("| Товар | Продавец | Было | Стало | Направление |")
        lines.append("|---|---|---:|---:|---|")
        for mover in movers:
            arrow = "▲" if mover["event"] == "up" else "▼"
            lines.append(
                f"| {clean_cell(mover['title'])} | {clean_cell(mover['seller_name'], 24)} | "
                f"{money(mover['old_price'])} | {money(mover['new_price'])} | {arrow} |"
            )
        lines.append("")

    lines.append("## Топ продавцов по числу лотов")
    lines.append("")

    for category, latest in details:
        sellers = conn.execute(
            """
            SELECT seller_name, COUNT(*) AS lots
            FROM lots
            WHERE category_id = ? AND active = 1
            GROUP BY seller_name
            ORDER BY lots DESC
            LIMIT 5
            """,
            (category.id,),
        ).fetchall()
        lines.append(f"### {category.game} / {category.section}")
        lines.append("")
        if not sellers:
            lines.append("_Нет данных._")
            lines.append("")
            continue
        lines.append("| Продавец | Лотов |")
        lines.append("|---|---:|")
        for seller in sellers:
            lines.append(f"| {clean_cell(seller['seller_name'], 32)} | {seller['lots']} |")
        lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a markdown market report")
    parser.add_argument("--stdout-only", action="store_true", help="do not write a file")
    args = parser.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")
    conn = connect()
    report = build_report(conn, config.CATEGORIES)

    print(report)

    if not args.stdout_only:
        config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        path = config.REPORTS_DIR / f"{stamp}.md"
        path.write_text(report, encoding="utf-8")
        print(f"\nSaved: {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
