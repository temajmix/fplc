from __future__ import annotations

import html
import sys
from datetime import datetime

from . import config
from .db import connect
from .insights import category_insights
from .items import brawl_groups, cs2_groups, load_active, money


def sparkline(values: list[float], width: int = 260, height: int = 56) -> str:
    if len(values) < 2:
        return ""
    low, high = min(values), max(values)
    span = high - low or 1.0
    points = []
    for index, value in enumerate(values):
        x = index / (len(values) - 1) * (width - 4) + 2
        y = height - (value - low) / span * (height - 8) - 4
        points.append(f"{x:.1f},{y:.1f}")
    return (
        f'<svg class="spark" viewBox="0 0 {width} {height}" '
        f'preserveAspectRatio="none" role="img">'
        f'<polyline points="{" ".join(points)}" fill="none" '
        f'stroke="currentColor" stroke-width="2" /></svg>'
    )


def delta_badge(value: float | None) -> str:
    if value is None:
        return '<span class="delta flat">—</span>'
    css = "up" if value > 0 else "down" if value < 0 else "flat"
    return f'<span class="delta {css}">{value:+.1f}%</span>'


def render_card(item: dict, history: list[float]) -> str:
    currency = item["currency"]
    cells = [
        ("Лоты", f"{item['lots']}", ""),
        ("Продавцы", f"{item['sellers']}", ""),
        ("Медиана", f"{money(item['median'])} {currency}", ""),
        ("p25–p75", f"{money(item['p25'])} – {money(item['p75'])}", ""),
        ("Онлайн", f"{item['online_share']:.0%}", ""),
        ("Топ-10", f"{item['top10_share']:.0%}", ""),
    ]
    metrics = "".join(
        f'<div class="metric"><span>{label}</span><strong>{value}</strong></div>'
        for label, value, _ in cells
    )
    return f"""
    <section class="card">
      <header>
        <div>
          <h2>{html.escape(item['game'])} <span class="muted">/ {html.escape(item['section'])}</span></h2>
          <p class="sub">HHI {item['hhi']:.3f} · сменяемость {item['churn']:.1%} ·
             новых {item['new_lots']} · ушли {item['gone_lots']}</p>
        </div>
        {delta_badge(item['delta_pct'])}
      </header>
      <div class="metrics">{metrics}</div>
      {sparkline(history)}
    </section>"""


def render_cs2_table(items: list[dict]) -> str:
    rows = []
    for item in items[:20]:
        spread = item["max"] / item["median"] if item["median"] else 0
        spread_class = "hot" if spread >= 2 else ""
        rows.append(
            "<tr>"
            f"<td>{html.escape(item['title'])}</td>"
            f"<td class=\"muted\">{html.escape(item['quality'] or '—')}</td>"
            f"<td class=\"num\">{item['lots']}</td>"
            f"<td class=\"num\">{item['sellers']}</td>"
            f"<td class=\"num\">{money(item['min'])}</td>"
            f"<td class=\"num strong\">{money(item['median'])}</td>"
            f"<td class=\"num\">{money(item['max'])}</td>"
            f"<td class=\"num {spread_class}\">{spread:.1f}×</td>"
            "</tr>"
        )
    return (
        "<table><thead><tr><th>Позиция</th><th>Качество</th><th>Лотов</th>"
        "<th>Продавцов</th><th>Мин</th><th>Медиана</th><th>Макс</th><th>Разброс</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )


def render_brawl_table(items: list[dict]) -> str:
    rows = []
    for item in items:
        rows.append(
            "<tr>"
            f"<td class=\"num strong\">{item['quantity']}</td>"
            f"<td class=\"num\">{item['lots']}</td>"
            f"<td class=\"num\">{money(item['min'])}</td>"
            f"<td class=\"num strong\">{money(item['median'])}</td>"
            f"<td class=\"num\">{money(item['max'])}</td>"
            "</tr>"
        )
    return (
        "<table><thead><tr><th>Объём, гемов</th><th>Лотов</th>"
        "<th>Мин за 100</th><th>Медиана за 100</th><th>Макс за 100</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )


def build_html(conn) -> str:
    insights = [item for item in (category_insights(conn, c) for c in config.CATEGORIES) if item]
    histories = {}
    for category in config.CATEGORIES:
        values = [
            row["median"]
            for row in conn.execute(
                "SELECT median FROM snapshots WHERE category_id = ? AND median IS NOT NULL "
                "ORDER BY id ASC",
                (category.id,),
            )
        ][-40:]
        histories[category.id] = values

    cards = "".join(render_card(item, histories[item["category_id"]]) for item in insights)
    cs2 = cs2_groups(load_active(conn, 1906))
    brawl = brawl_groups(load_active(conn, 967))
    updated = datetime.now().strftime("%Y-%m-%d %H:%M")

    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FPLC — индекс рынка</title>
<style>
  :root {{
    color-scheme: dark;
    --bg: #0e1116; --card: #161b22; --line: #262d38;
    --text: #e6edf3; --muted: #8b949e; --accent: #58a6ff;
    --up: #3fb950; --down: #f85149;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--bg); color: var(--text);
    font: 15px/1.5 -apple-system, "Segoe UI", Roboto, sans-serif;
  }}
  .wrap {{ max-width: 1120px; margin: 0 auto; padding: 32px 20px 64px; }}
  header.top {{ display: flex; align-items: baseline; justify-content: space-between; gap: 16px; }}
  h1 {{ margin: 0; font-size: 26px; letter-spacing: -.02em; }}
  h1 span {{ color: var(--accent); }}
  .sub, .muted {{ color: var(--muted); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; margin: 24px 0; }}
  .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 18px; }}
  .card header {{ display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }}
  .card h2 {{ font-size: 16px; margin: 0 0 4px; }}
  .sub {{ margin: 0; font-size: 12px; }}
  .delta {{ font-variant-numeric: tabular-nums; font-weight: 600; padding: 4px 9px; border-radius: 999px; font-size: 13px; }}
  .delta.up {{ color: var(--up); background: rgba(63,185,80,.12); }}
  .delta.down {{ color: var(--down); background: rgba(248,81,73,.12); }}
  .delta.flat {{ color: var(--muted); background: rgba(139,148,158,.12); }}
  .metrics {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 16px 0 10px; }}
  .metric span {{ display: block; font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
  .metric strong {{ font-size: 16px; font-variant-numeric: tabular-nums; }}
  .spark {{ width: 100%; height: 56px; color: var(--accent); opacity: .9; }}
  h3 {{ margin: 36px 0 12px; font-size: 18px; }}
  table {{ width: 100%; border-collapse: collapse; background: var(--card); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }}
  th, td {{ padding: 9px 12px; border-bottom: 1px solid var(--line); text-align: left; }}
  th {{ font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); font-weight: 600; }}
  tr:last-child td {{ border-bottom: 0; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  td.strong {{ font-weight: 600; }}
  td.hot {{ color: var(--down); font-weight: 600; }}
  footer {{ margin-top: 40px; color: var(--muted); font-size: 12px; }}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div>
      <h1>FPLC <span>index</span></h1>
      <p class="sub">Публичные лоты FunPay · цены в RUB · обновлено {updated}</p>
    </div>
  </header>

  <div class="grid">{cards}</div>

  <h3>CS2 — топ позиций по числу лотов</h3>
  {render_cs2_table(cs2)}

  <h3>Brawl Stars — цена 100 гемов</h3>
  {render_brawl_table(brawl)}

  <footer>FPLC · данные: funpay.com · медиана и разброс считаются по активным лотам продажи</footer>
</div>
</body>
</html>"""


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    conn = connect()
    html_text = build_html(conn)
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.REPORTS_DIR / "dashboard.html"
    path.write_text(html_text, encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
