from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import config
from .dashboard import sparkline
from .db import connect
from .items import money
from .web import (
    category_metrics,
    delta_pct,
    latest_segments,
    median_history,
    segment_history,
    segment_lots,
    segment_movers,
    snapshots,
)

SITE_DIR = config.ROOT / "site"
BOT_URL = "https://t.me/FunPayExtAnalyticBot"
BASE_HTML = (config.ROOT / "src/templates/base.html").read_text(encoding="utf-8")
CSS = re.search(r"<style>(.*?)</style>", BASE_HTML, re.S).group(1) + """
.btn {
  display: inline-block; background: var(--accent); color: #08111d;
  padding: 10px 14px; border-radius: 10px; font-weight: 650; margin: 8px 0;
}
.hero-actions { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 14px; }
.scenario { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; margin: 12px 0 0; }
.scenario > div { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 14px; }
.scenario h4 { margin: 0 0 6px; font-size: 14px; }
.scenario p { margin: 0; color: var(--muted); font-size: 13px; }
"""


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""))


def slug(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def money_out(value) -> str:
    return money(value)


def delta_badge(value) -> str:
    if value is None:
        return '<span class="delta flat">—</span>'
    css = "up" if value > 0 else "down" if value < 0 else "flat"
    return f'<span class="delta {css}">{value:+.1f}%</span>'


def page(title: str, content: str, root: str, description: str) -> str:
    nav = "".join(
        f'<a href="{root}c/{category.id}/">{esc(category.game)}</a>'
        for category in config.CATEGORIES
    )
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<style>{CSS}</style>
</head>
<body>
<header class="topbar">
  <div class="wrap bar">
    <a class="brand" href="{root}index.html">FPLC <span>index</span></a>
    <nav>{nav}</nav>
  </div>
</header>
<main class="wrap">{content}</main>
<footer class="wrap">
  FPLC · публичные лоты FunPay · обновлено {datetime.now():%Y-%m-%d %H:%M} ·
  <a href="{BOT_URL}">бот</a>
</footer>
</body>
</html>"""


def card_html(card: dict, root: str) -> str:
    snapshot = card["snapshot"]
    metrics = card["metrics"]
    return f"""<a class="card" href="{root}c/{card['category'].id}/">
  <header>
    <div>
      <h2>{esc(card['category'].game)} <span class="muted">/ {esc(card['category'].section)}</span></h2>
      <p class="sub">снимок {esc(str(snapshot['ts']).replace('T', ' ')[5:16])}</p>
    </div>
    {delta_badge(card['delta'])}
  </header>
  <div class="metrics">
    <div class="metric"><span>Медиана</span><strong>{money_out(snapshot['median'])} ₽</strong></div>
    <div class="metric"><span>Лоты</span><strong>{snapshot['lots']}</strong></div>
    <div class="metric"><span>Продавцы</span><strong>{snapshot['sellers']}</strong></div>
    <div class="metric"><span>Онлайн</span><strong>{metrics['online']:.0%}</strong></div>
    <div class="metric"><span>Топ-10</span><strong>{metrics['top10']:.0%}</strong></div>
    <div class="metric"><span>p25–p75</span><strong>{money_out(snapshot['p25'])} – {money_out(snapshot['p75'])}</strong></div>
  </div>
  {sparkline(card['history'])}
</a>"""


def index_page(conn) -> str:
    cards = []
    for category in config.CATEGORIES:
        rows = snapshots(conn, category.id)
        if not rows:
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        cards.append({
            "category": category,
            "snapshot": latest,
            "delta": delta_pct(latest, previous),
            "history": median_history(conn, category.id),
            "metrics": category_metrics(conn, category.id),
        })

    example = conn.execute(
        "SELECT label, p25, median, p75 FROM segment_stats "
        "WHERE category_id = 967 AND label LIKE '170%' ORDER BY ts DESC LIMIT 1"
    ).fetchone()
    example_html = ""
    if example:
        example_html = (
            f'<p class="note">Пример: <b>{esc(example["label"])}</b> — '
            f'p25 {money_out(example["p25"])} ₽, медиана {money_out(example["median"])} ₽, '
            f'p75 {money_out(example["p75"])} ₽. Выше p75 — дорого, ниже p25 — дёшево.</p>'
        )

    movers = segment_movers(conn, limit=12)
    mover_rows = "".join(
        f"""<tr>
          <td class="muted">{esc(item['category'].game)}</td>
          <td class="title"><a href="c/{item['category'].id}/s/{slug(item['key'])}.html">{esc(item['label'])}</a></td>
          <td class="num">{item['lots']}</td>
          <td class="num">{money_out(item['old'])}</td>
          <td class="num"><strong>{money_out(item['new'])}</strong></td>
          <td class="num"><span class="delta {'up' if item['change'] > 0 else 'down'}">{item['change']:+.1f}%</span></td>
        </tr>"""
        for item in movers
    )

    content = f"""
<section class="hero">
  <h1>Индекс рынка цифровых товаров</h1>
  <p>Цены, сегменты и история публичных лотов FunPay. Смотрим не на отдельный лот, а на рынок целиком.</p>
  {example_html}
  <div class="hero-actions">
    <a class="btn" href="{BOT_URL}">Открыть бота</a>
    <a class="btn" href="#how" style="background:var(--panel);color:var(--text);border:1px solid var(--line)">Как пользоваться</a>
  </div>
</section>

<div class="grid">{''.join(card_html(card, '') for card in cards)}</div>

<h3>Движения рынка</h3>
<div class="table-wrap">
  <table>
    <thead><tr><th>Ниша</th><th>Сегмент</th><th class="num">Лоты</th><th class="num">Было</th><th class="num">Стало</th><th class="num">Δ</th></tr></thead>
    <tbody>{mover_rows or '<tr><td colspan="6" class="empty">Движений больше 1% пока нет.</td></tr>'}</tbody>
  </table>
</div>

<h3 id="how">Как этим пользоваться</h3>
<div class="scenario">
  <div><h4>Продавцу</h4><p>Открой нишу, найди свой сегмент и сравни цену с медианой и p25. Если ты выше p75 — тебя обходят.</p></div>
  <div><h4>Оптовику</h4><p>Смотри «Движения рынка»: где медиана просела — там демпинг, где выросла — дефицит.</p></div>
  <div><h4>Алерты</h4><p>На странице сегмента нажми «Алерт в Telegram». Бот спросит порог и напишет, когда медиана его пересечёт.</p></div>
</div>
"""
    return page("FPLC — индекс рынка цифровых товаров", content, "", "Цены, сегменты и история публичных лотов FunPay.")


def category_page(conn, category) -> str:
    rows = snapshots(conn, category.id)
    if not rows:
        return page(category.game, '<div class="empty">Нет данных.</div>', "../../", "")
    latest = rows[0]
    previous = rows[1] if len(rows) > 1 else None
    segments, segments_ts = latest_segments(conn, category.id)
    metrics = category_metrics(conn, category.id)

    table_rows = "".join(
        f"""<tr>
          <td class="title"><a href="s/{slug(item['segment_key'])}.html">{esc(item['label'])}</a></td>
          <td class="num">{item['lots']}</td>
          <td class="num">{item['sellers']}</td>
          <td class="num">{money_out(item['min_price'])}</td>
          <td class="num">{money_out(item['p25'])}</td>
          <td class="num"><strong>{money_out(item['median'])}</strong></td>
          <td class="num">{money_out(item['p75'])}</td>
          <td class="num">{money_out(item['max_price'])}</td>
        </tr>"""
        for item in segments
    )

    content = f"""
<div class="crumb"><a href="../../index.html">Обзор</a> / {esc(category.game)} / {esc(category.section)}</div>
<section class="head">
  <div>
    <h1>{esc(category.game)} <span class="muted">/ {esc(category.section)}</span></h1>
    <p class="sub">Снимок {esc(str(latest['ts']).replace('T', ' ')[5:16])} · {latest['lots']} лотов · {latest['sellers']} продавцов</p>
  </div>
  <div class="head-stats">
    <div><span>Медиана</span><strong>{money_out(latest['median'])} ₽</strong></div>
    <div><span>p25–p75</span><strong>{money_out(latest['p25'])} – {money_out(latest['p75'])}</strong></div>
    <div><span>Онлайн</span><strong>{metrics['online']:.0%}</strong></div>
    <div><span>Топ-10</span><strong>{metrics['top10']:.0%}</strong></div>
  </div>
</section>
{delta_badge(delta_pct(latest, previous))}
{sparkline(median_history(conn, category.id))}
<input id="search" class="search" placeholder="Поиск по сегментам…" autocomplete="off">
<div class="table-wrap">
  <table id="segments">
    <thead><tr><th>Сегмент</th><th class="num">Лоты</th><th class="num">Продавцы</th><th class="num">Мин</th><th class="num">p25</th><th class="num">Медиана</th><th class="num">p75</th><th class="num">Макс</th></tr></thead>
    <tbody>{table_rows or '<tr><td colspan="8" class="empty">Сегменты ещё не накоплены.</td></tr>'}</tbody>
  </table>
</div>
<p class="note">Снимок {esc(str(segments_ts).replace('T', ' ')[5:16])}. Нажми на сегмент, чтобы увидеть историю, текущие лоты и алерт.</p>
<script>
const input = document.getElementById('search');
if (input) {{
  const rows = Array.from(document.querySelectorAll('#segments tbody tr'));
  input.addEventListener('input', () => {{
    const q = input.value.trim().toLowerCase();
    for (const row of rows) {{
      row.style.display = !q || row.textContent.toLowerCase().includes(q) ? '' : 'none';
    }}
  }});
}}
</script>
"""
    return page(f"{category.game} — FPLC", content, "../../", f"Цены и сегменты {category.game} на FunPay.")


def segment_page(conn, category, key: str) -> str:
    history = segment_history(conn, category.id, key)
    if not history:
        return page("Сегмент", '<div class="empty">Нет данных.</div>', "../../../", "")
    latest = history[-1]
    lots = segment_lots(conn, category.id, key)
    slug_value = slug(key)
    label = latest["label"] if "label" in latest.keys() else key
    label = conn.execute(
        "SELECT label FROM segment_stats WHERE category_id = ? AND segment_key = ? "
        "ORDER BY ts DESC LIMIT 1",
        (category.id, key),
    ).fetchone()[0] or key

    history_rows = "".join(
        f"""<tr>
          <td>{esc(str(row['ts']).replace('T', ' ')[5:16])}</td>
          <td class="num">{row['lots']}</td>
          <td class="num">{row['sellers']}</td>
          <td class="num">{money_out(row['min_price'])}</td>
          <td class="num"><strong>{money_out(row['median'])}</strong></td>
          <td class="num">{money_out(row['max_price'])}</td>
        </tr>"""
        for row in reversed(history)
    )
    lot_rows = "".join(
        f"""<tr>
          <td class="title">{esc(row['title'])}</td>
          <td>{esc(row['seller_name'])}</td>
          <td>{'<span class="tag on">online</span>' if row['online'] else '<span class="tag off">offline</span>'}</td>
          <td class="num">{row['qty'] if row['qty'] is not None else '—'}</td>
          <td class="num"><strong>{money_out(row['price'])} ₽</strong></td>
          <td class="num"><a class="pill" href="https://funpay.com/lots/offer?id={row['offer_id']}" target="_blank" rel="noopener">FunPay</a></td>
        </tr>"""
        for row in lots
    )

    content = f"""
<div class="crumb"><a href="../../../index.html">Обзор</a> / <a href="../"> {esc(category.game)}</a> / {esc(label)}</div>
<section class="head">
  <div>
    <h1>{esc(label)}</h1>
    <p class="sub">{esc(category.game)} / {esc(category.section)} · последний снимок {esc(str(latest['ts']).replace('T', ' ')[5:16])}</p>
  </div>
  <div class="head-stats">
    <div><span>Медиана</span><strong>{money_out(latest['median'])} ₽</strong></div>
    <div><span>p25–p75</span><strong>{money_out(latest['p25'])} – {money_out(latest['p75'])}</strong></div>
    <div><span>Лоты</span><strong>{latest['lots']}</strong></div>
    <div><span>Продавцы</span><strong>{latest['sellers']}</strong></div>
  </div>
</section>

<a class="btn" href="{BOT_URL}?start=alert_{category.id}_{slug_value}">🔔 Алерт в Telegram</a>
<p class="note">Бот спросит направление и порог, а потом напишет, когда медиана сегмента его пересечёт.</p>

{sparkline([row['median'] for row in history])}

<h3>История</h3>
<div class="table-wrap"><table>
<thead><tr><th>Снимок</th><th class="num">Лоты</th><th class="num">Продавцы</th><th class="num">Мин</th><th class="num">Медиана</th><th class="num">Макс</th></tr></thead>
<tbody>{history_rows}</tbody>
</table></div>

<h3>Сейчас в продаже</h3>
<div class="table-wrap"><table>
<thead><tr><th>Лот</th><th>Продавец</th><th>Статус</th><th class="num">Наличие</th><th class="num">Цена</th><th></th></tr></thead>
<tbody>{lot_rows or '<tr><td colspan="6" class="empty">Активных лотов нет.</td></tr>'}</tbody>
</table></div>
<p class="note">До 100 самых дешёвых активных лотов сегмента.</p>
"""
    return page(f"{label} — FPLC", content, "../../../", f"История цен: {label}.")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload) -> None:
    write(path, json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for name in ("assets", "c", "api"):
        target = SITE_DIR / name
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
    index = SITE_DIR / "index.html"
    if index.exists():
        index.unlink()
    (SITE_DIR / "assets").mkdir(parents=True, exist_ok=True)
    (SITE_DIR / "assets/style.css").write_text(CSS, encoding="utf-8")
    (SITE_DIR / ".nojekyll").write_text("", encoding="utf-8")

    conn = connect()
    pages = 0
    write(SITE_DIR / "index.html", index_page(conn))
    pages += 1

    overview = []
    for category in config.CATEGORIES:
        rows = snapshots(conn, category.id)
        if not rows:
            write(SITE_DIR / f"c/{category.id}/index.html", category_page(conn, category))
            pages += 1
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        segments, segments_ts = latest_segments(conn, category.id)
        write(SITE_DIR / f"c/{category.id}/index.html", category_page(conn, category))
        pages += 1

        overview.append({
            "id": category.id,
            "game": category.game,
            "section": category.section,
            "ts": latest["ts"],
            "lots": latest["lots"],
            "sellers": latest["sellers"],
            "median": latest["median"],
            "p25": latest["p25"],
            "p75": latest["p75"],
            "delta_pct": delta_pct(latest, previous),
        })
        write_json(SITE_DIR / f"api/c/{category.id}/segments.json", [
            {
                "key": item["segment_key"],
                "label": item["label"],
                "lots": item["lots"],
                "sellers": item["sellers"],
                "min": item["min_price"],
                "p25": item["p25"],
                "median": item["median"],
                "p75": item["p75"],
                "max": item["max_price"],
            }
            for item in segments
        ])

        for item in segments:
            key = item["segment_key"]
            slug_value = slug(key)
            write(SITE_DIR / f"c/{category.id}/s/{slug_value}.html", segment_page(conn, category, key))
            pages += 1
            history = segment_history(conn, category.id, key)
            write_json(SITE_DIR / f"api/c/{category.id}/s/{slug_value}.json", {
                "key": key,
                "label": item["label"],
                "history": [
                    {
                        "ts": row["ts"],
                        "lots": row["lots"],
                        "sellers": row["sellers"],
                        "min": row["min_price"],
                        "p25": row["p25"],
                        "median": row["median"],
                        "p75": row["p75"],
                        "max": row["max_price"],
                    }
                    for row in history
                ],
            })

    write_json(SITE_DIR / "api/overview.json", overview)
    print("pages:", pages, "dir:", SITE_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
