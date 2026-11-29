from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from . import config
from .db import connect

MAX_DEALS = 5


def _ratio(part: int, total: int) -> float:
    return part / total if total else 0.0


def category_insights(conn, category) -> dict | None:
    snapshots = conn.execute(
        "SELECT * FROM snapshots WHERE category_id = ? ORDER BY id DESC LIMIT 2",
        (category.id,),
    ).fetchall()
    if not snapshots:
        return None

    latest = snapshots[0]
    previous = snapshots[1] if len(snapshots) > 1 else None
    rows = conn.execute(
        "SELECT * FROM lots WHERE category_id = ? AND active = 1",
        (category.id,),
    ).fetchall()

    total = len(rows)
    prices = sorted(row["price"] for row in rows if row["price"] and row["price"] > 0)
    median = latest["median"]
    online = sum(1 for row in rows if row["online"])

    seller_lots: dict[str, int] = {}
    seller_reviews: dict[str, int | None] = {}
    seller_names: dict[str, str] = {}
    for row in rows:
        key = str(row["seller_id"] or row["seller_name"])
        seller_lots[key] = seller_lots.get(key, 0) + 1
        seller_reviews.setdefault(key, row["seller_reviews"])
        seller_names.setdefault(key, row["seller_name"] or key)

    top_sellers = sorted(seller_lots.items(), key=lambda item: item[1], reverse=True)[:10]
    top10_share = _ratio(sum(count for _, count in top_sellers), total)
    hhi = sum((count / total) ** 2 for count in seller_lots.values()) if total else 0.0
    zero_review_sellers = sum(
        1 for reviews in seller_reviews.values() if not reviews
    )

    deals = []
    if median:
        cheap = [row for row in rows if row["price"] and 0 < row["price"] <= median * 0.5]
        cheap.sort(key=lambda row: row["price"])
        deals = [
            {
                "title": row["title"],
                "price": row["price"],
                "seller": row["seller_name"],
                "offer_id": row["offer_id"],
                "url": f"https://funpay.com/lots/offer?id={row['offer_id']}",
            }
            for row in cheap[:MAX_DEALS]
        ]
        deal_count = len(cheap)
        overpriced_count = sum(
            1 for row in rows if row["price"] and row["price"] >= median * 2
        )
    else:
        deal_count = overpriced_count = 0

    delta_pct = None
    if previous and previous["median"] and median:
        delta_pct = (median - previous["median"]) / previous["median"] * 100

    churn = _ratio(latest["new_lots"] + latest["gone_lots"], 2 * total)
    currency = latest["currency"] or ""
    entry_price = prices[0] if prices else None
    exit_price = latest["p25"]

    return {
        "category_id": category.id,
        "game": category.game,
        "section": category.section,
        "ts": latest["ts"],
        "currency": currency,
        "lots": total,
        "sellers": latest["sellers"],
        "median": median,
        "delta_pct": delta_pct,
        "p25": latest["p25"],
        "p75": latest["p75"],
        "entry_price": entry_price,
        "exit_price": exit_price,
        "online_share": _ratio(online, total),
        "top10_share": top10_share,
        "hhi": hhi,
        "zero_review_sellers": zero_review_sellers,
        "deal_count": deal_count,
        "deal_share": _ratio(deal_count, total),
        "overpriced_count": overpriced_count,
        "churn": churn,
        "new_lots": latest["new_lots"],
        "gone_lots": latest["gone_lots"],
        "price_up": latest["price_up"],
        "price_down": latest["price_down"],
        "top_sellers": [
            {
                "seller": seller_names.get(seller_id, seller_id),
                "lots": count,
                "reviews": seller_reviews.get(seller_id),
            }
            for seller_id, count in top_sellers
        ],
        "deals": deals,
    }


def _money(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def render_markdown(items: list[dict]) -> str:
    lines = ["# FPLC — пульс рынка", "", f"Сформирован: {datetime.now():%Y-%m-%d %H:%M}", ""]

    for item in items:
        currency = item["currency"]
        delta = "—" if item["delta_pct"] is None else f"{item['delta_pct']:+.1f}%"
        lines.append(f"## {item['game']} / {item['section']}")
        lines.append("")
        lines.append(f"- Лоты: **{item['lots']}**, продавцы: **{item['sellers']}**")
        lines.append(
            f"- Медиана: **{_money(item['median'])} {currency}** "
            f"(p25 {_money(item['p25'])} — p75 {_money(item['p75'])}), Δ {delta}"
        )
        lines.append(
            f"- Цена входа: {_money(item['entry_price'])} {currency}, "
            f"цена выхода (p25): {_money(item['exit_price'])} {currency}"
        )
        lines.append(
            f"- Онлайн: {item['online_share']:.0%}, "
            f"топ-10 продавцов: {item['top10_share']:.0%} лотов, HHI {item['hhi']:.3f}"
        )
        lines.append(
            f"- Сделки ниже 50% медианы: {item['deal_count']} "
            f"({item['deal_share']:.1%}), дороже 2× медианы: {item['overpriced_count']}"
        )
        lines.append(
            f"- Сменяемость за снимок: {item['churn']:.1%} "
            f"(+{item['new_lots']}/-{item['gone_lots']}, "
            f"цен вверх {item['price_up']}, вниз {item['price_down']})"
        )
        lines.append("")

        if item["deals"]:
            lines.append("### Лоты ниже половины медианы")
            lines.append("")
            lines.append("| Товар | Цена | Продавец |")
            lines.append("|---|---:|---|")
            for deal in item["deals"]:
                title = (deal["title"] or "—").replace("|", "\\|")
                lines.append(
                    f"| [{title[:60]}]({deal['url']}) | "
                    f"{_money(deal['price'])} {currency} | {deal['seller']} |"
                )
            lines.append("")

        if item["top_sellers"]:
            lines.append("### Крупнейшие продавцы")
            lines.append("")
            lines.append("| Продавец | Лотов | Отзывов |")
            lines.append("|---|---:|---:|")
            for seller in item["top_sellers"][:5]:
                lines.append(
                    f"| {seller['seller']} | {seller['lots']} | "
                    f"{seller['reviews'] if seller['reviews'] is not None else '—'} |"
                )
            lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Market pulse from recent snapshots")
    parser.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    args = parser.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")
    conn = connect()
    items = [item for item in (category_insights(conn, c) for c in config.CATEGORIES) if item]

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(items))

    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    (config.REPORTS_DIR / f"pulse-{stamp}.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
