from __future__ import annotations

import argparse
from datetime import datetime

from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for

from . import config
from .alerts import create_alert
from .dashboard import sparkline
from .db import connect

app = Flask(__name__, template_folder="templates")


def db():
    if "db" not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def close_db(_error):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@app.context_processor
def inject_nav():
    return {
        "nav_categories": config.CATEGORIES,
        "now": datetime.now(),
        "sparkline": sparkline,
    }


def category_or_404(cid: int):
    for category in config.CATEGORIES:
        if category.id == cid:
            return category
    abort(404)


def money_filter(value) -> str:
    if value is None:
        return "—"
    return f"{float(value):,.2f}".replace(",", " ")


def pct_filter(value) -> str:
    if value is None:
        return "—"
    return f"{float(value):.1%}"


def short_ts(value) -> str:
    if not value:
        return "—"
    return str(value).replace("T", " ")[5:16]


app.add_template_filter(money_filter, "money")
app.add_template_filter(pct_filter, "pct")
app.add_template_filter(short_ts, "short_ts")


def snapshots(conn, cid: int):
    return conn.execute(
        "SELECT * FROM snapshots WHERE category_id = ? ORDER BY id DESC LIMIT 2",
        (cid,),
    ).fetchall()


def delta_pct(latest, previous) -> float | None:
    if not previous or not previous["median"] or not latest["median"]:
        return None
    return (latest["median"] - previous["median"]) / previous["median"] * 100


def median_history(conn, cid: int, limit: int = 60) -> list[float]:
    values = [
        row["median"]
        for row in conn.execute(
            "SELECT median FROM snapshots WHERE category_id = ? AND median IS NOT NULL "
            "ORDER BY id ASC",
            (cid,),
        )
    ]
    return values[-limit:]


def latest_segments(conn, cid: int):
    ts = conn.execute(
        "SELECT MAX(ts) FROM segment_stats WHERE category_id = ?", (cid,)
    ).fetchone()[0]
    if not ts:
        return [], None
    rows = conn.execute(
        "SELECT * FROM segment_stats WHERE category_id = ? AND ts = ? "
        "ORDER BY lots DESC, sellers DESC",
        (cid, ts),
    ).fetchall()
    return rows, ts


def category_metrics(conn, cid: int) -> dict:
    total = conn.execute(
        "SELECT COUNT(*) FROM lots WHERE category_id = ? AND active = 1", (cid,)
    ).fetchone()[0]
    if not total:
        return {"lots": 0, "online": 0.0, "top10": 0.0}
    online = conn.execute(
        "SELECT AVG(online) FROM lots WHERE category_id = ? AND active = 1", (cid,)
    ).fetchone()[0] or 0.0
    seller_counts = [
        row[0]
        for row in conn.execute(
            "SELECT COUNT(*) FROM lots WHERE category_id = ? AND active = 1 "
            "GROUP BY COALESCE(seller_id, seller_name) ORDER BY COUNT(*) DESC",
            (cid,),
        )
    ]
    top10 = sum(seller_counts[:10]) / total
    return {"lots": total, "online": online, "top10": top10}


def segment_history(conn, cid: int, key: str):
    return conn.execute(
        "SELECT ts, lots, sellers, min_price, p25, median, p75, max_price "
        "FROM segment_stats WHERE category_id = ? AND segment_key = ? ORDER BY ts ASC",
        (cid, key),
    ).fetchall()


def segment_movers(conn, limit: int = 12) -> list[dict]:
    movers: list[dict] = []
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
            if not old or not old["median"] or not row["median"]:
                continue
            if row["lots"] < 5:
                continue
            change = (row["median"] - old["median"]) / old["median"] * 100
            if abs(change) < 1:
                continue
            movers.append({
                "category": category,
                "key": key,
                "label": row["label"],
                "lots": row["lots"],
                "old": old["median"],
                "new": row["median"],
                "change": change,
            })
    movers.sort(key=lambda item: abs(item["change"]), reverse=True)
    return movers[:limit]


def segment_lots(conn, cid: int, key: str, limit: int = 100):
    return conn.execute(
        "SELECT offer_id, title, price, seller_name, online, qty FROM lots "
        "WHERE category_id = ? AND segment_key = ? AND active = 1 "
        "ORDER BY price ASC LIMIT ?",
        (cid, key, limit),
    ).fetchall()


@app.route("/")
def index():
    conn = db()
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
    return render_template("index.html", cards=cards, movers=segment_movers(conn))


@app.route("/c/<int:cid>")
def category(cid: int):
    cat = category_or_404(cid)
    conn = db()
    rows = snapshots(conn, cid)
    if not rows:
        abort(404)
    latest = rows[0]
    previous = rows[1] if len(rows) > 1 else None
    segments, segments_ts = latest_segments(conn, cid)
    return render_template(
        "category.html",
        category=cat,
        snapshot=latest,
        delta=delta_pct(latest, previous),
        metrics=category_metrics(conn, cid),
        history=median_history(conn, cid),
        segments=segments,
        segments_ts=segments_ts,
    )


@app.route("/c/<int:cid>/s/<path:key>")
def segment(cid: int, key: str):
    cat = category_or_404(cid)
    conn = db()
    history = segment_history(conn, cid, key)
    if not history:
        abort(404)
    label_row = conn.execute(
        "SELECT label FROM segment_stats WHERE category_id = ? AND segment_key = ? "
        "ORDER BY ts DESC LIMIT 1",
        (cid, key),
    ).fetchone()
    label = label_row["label"] if label_row else key
    lots = segment_lots(conn, cid, key)
    return render_template(
        "segment.html",
        category=cat,
        key=key,
        label=label,
        history=history,
        medians=[row["median"] for row in history],
        lots=lots,
        latest=history[-1],
    )


@app.route("/api/overview")
def api_overview():
    conn = db()
    payload = []
    for category in config.CATEGORIES:
        rows = snapshots(conn, category.id)
        if not rows:
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        payload.append({
            "id": category.id,
            "game": category.game,
            "section": category.section,
            "ts": latest["ts"],
            "lots": latest["lots"],
            "sellers": latest["sellers"],
            "median": latest["median"],
            "p25": latest["p25"],
            "p75": latest["p75"],
            "currency": latest["currency"],
            "delta_pct": delta_pct(latest, previous),
            "metrics": category_metrics(conn, category.id),
        })
    return jsonify(payload)


@app.route("/alerts", methods=["POST"])
def create_alert_route():
    try:
        category_id = int(request.form["category_id"])
        segment_key = request.form["segment_key"]
        direction = request.form["direction"]
        threshold = float(request.form["threshold"])
        chat_id = request.form["chat_id"].strip()
        create_alert(db(), chat_id, category_id, segment_key, direction, threshold)
    except (KeyError, ValueError):
        abort(400)
    return redirect(url_for("segment", cid=category_id, key=segment_key, alert=1))


@app.route("/health")
def health():
    return {"ok": True}


@app.route("/api/c/<int:cid>/segments")
def api_segments(cid: int):
    category_or_404(cid)
    conn = db()
    segments, ts = latest_segments(conn, cid)
    return jsonify({
        "category_id": cid,
        "ts": ts,
        "segments": [
            {
                "key": row["segment_key"],
                "label": row["label"],
                "lots": row["lots"],
                "sellers": row["sellers"],
                "min": row["min_price"],
                "p25": row["p25"],
                "median": row["median"],
                "p75": row["p75"],
                "max": row["max_price"],
                "currency": row["currency"],
            }
            for row in segments
        ],
    })


@app.route("/api/c/<int:cid>/s/<path:key>")
def api_segment(cid: int, key: str):
    category_or_404(cid)
    conn = db()
    history = segment_history(conn, cid, key)
    if not history:
        abort(404)
    return jsonify({
        "category_id": cid,
        "key": key,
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FPLC web product")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args(argv)
    app.run(host=args.host, port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
