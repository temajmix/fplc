from __future__ import annotations

import sys
from datetime import datetime

from . import config
from .db import connect
from .items import brawl_groups, load_active, money

KEY_VOLUMES = (30, 170, 950, 2000, 4000)


def _delta(latest, previous) -> str:
    if not previous or not previous["median"] or not latest["median"]:
        return "—"
    pct = (latest["median"] - previous["median"]) / previous["median"] * 100
    return f"{pct:+.1f}%"


def build_digest(conn) -> str:
    lines = [f"📊 FPLC · {datetime.now():%d.%m.%Y}", ""]

    for category in config.CATEGORIES:
        rows = conn.execute(
            "SELECT * FROM snapshots WHERE category_id = ? ORDER BY id DESC LIMIT 2",
            (category.id,),
        ).fetchall()
        if not rows:
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        lines.append(
            f"**{category.game} / {category.section}**: "
            f"медиана {money(latest['median'])} ₽ "
            f"({_delta(latest, previous)}), {latest['lots']} лотов, "
            f"{latest['sellers']} продавцов."
        )

    lines.append("")
    lines.append("**Движения цен (CS2):**")
    latest_ts = conn.execute(
        "SELECT ts FROM snapshots WHERE category_id = 1906 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if latest_ts:
        movers = conn.execute(
            """
            SELECT e.event, e.old_price, e.new_price, l.title
            FROM lot_events e
            JOIN lots l ON l.category_id = e.category_id AND l.offer_id = e.offer_id
            WHERE e.category_id = 1906 AND e.ts = ? AND e.event IN ('up', 'down')
            ORDER BY ABS(COALESCE(e.new_price, 0) - COALESCE(e.old_price, 0)) DESC
            LIMIT 3
            """,
            (latest_ts["ts"],),
        ).fetchall()
        for mover in movers:
            arrow = "▲" if mover["event"] == "up" else "▼"
            lines.append(
                f"{arrow} {mover['title'][:48]}: "
                f"{money(mover['old_price'])} → {money(mover['new_price'])} ₽"
            )

    brawl = {item["quantity"]: item for item in brawl_groups(load_active(conn, 967))}
    if brawl:
        lines.append("")
        lines.append("**Brawl Stars, цена 100 гемов:**")
        for volume in KEY_VOLUMES:
            item = brawl.get(volume)
            if item:
                lines.append(
                    f"· {volume} гемов — {money(item['median'])} ₽ "
                    f"({item['lots']} лотов)"
                )

    lines.append("")
    lines.append(f"🌐 {config.SITE_URL}/")
    lines.append("🔔 Алерты: @FunPayExtAnalyticBot")
    lines.append("_Данные: публичные лоты FunPay. Не является инвестиционной рекомендацией._")
    return "\n".join(lines)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    conn = connect()
    digest = build_digest(conn)
    print(digest)
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.REPORTS_DIR / "digest.md").write_text(digest, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
