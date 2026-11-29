from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import datetime, timedelta, timezone

from . import config
from .db import connect
from .telegram import load_env, send

COOLDOWN = timedelta(hours=6)


def latest_segment(conn, category_id: int, key: str):
    return conn.execute(
        "SELECT ts, label, median, currency FROM segment_stats "
        "WHERE category_id = ? AND segment_key = ? ORDER BY ts DESC LIMIT 1",
        (category_id, key),
    ).fetchone()


def create_alert(conn, chat_id: str, category_id: int, segment_key: str,
                 direction: str, threshold: float) -> int:
    if direction not in ("below", "above"):
        raise ValueError("direction must be below or above")
    if threshold <= 0:
        raise ValueError("threshold must be positive")
    if not chat_id:
        raise ValueError("chat_id is required")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cursor = conn.execute(
        "INSERT INTO alerts (created_ts, chat_id, category_id, segment_key, "
        "direction, threshold) VALUES (?, ?, ?, ?, ?, ?)",
        (now, str(chat_id), category_id, segment_key, direction, float(threshold)),
    )
    conn.commit()
    return cursor.lastrowid


def check_alerts(conn, dry_run: bool = False) -> int:
    now = datetime.now(timezone.utc)
    alerts = conn.execute("SELECT * FROM alerts WHERE active = 1 ORDER BY id").fetchall()
    fired = 0

    for alert in alerts:
        row = latest_segment(conn, alert["category_id"], alert["segment_key"])
        if not row or row["median"] is None:
            continue
        median = row["median"]
        hit = (
            (alert["direction"] == "below" and median <= alert["threshold"])
            or (alert["direction"] == "above" and median >= alert["threshold"])
        )
        if not hit:
            continue

        if alert["last_fired_ts"]:
            try:
                last = datetime.fromisoformat(alert["last_fired_ts"])
            except ValueError:
                last = None
            if last and now - last < COOLDOWN:
                continue

        label = row["label"] or alert["segment_key"]
        word = "ниже" if alert["direction"] == "below" else "выше"
        slug = hashlib.sha1(alert["segment_key"].encode("utf-8")).hexdigest()[:12]
        text = (
            f"🔔 FPLC: {label}\n"
            f"Медиана {median:.2f} ₽ — {word} порога {alert['threshold']:.2f} ₽.\n"
            f"{config.SITE_URL}/c/{alert['category_id']}/s/{slug}.html"
        )

        if dry_run:
            print(f"[dry-run] chat={alert['chat_id']}\n{text}\n")
        else:
            try:
                send(alert["chat_id"], text)
            except SystemExit as error:
                print(f"alert {alert['id']}: send failed: {error}")
                continue

        conn.execute(
            "UPDATE alerts SET last_fired_ts = ? WHERE id = ?",
            (now.isoformat(timespec="seconds"), alert["id"]),
        )
        conn.commit()
        fired += 1

    return fired


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FPLC Telegram alerts")
    parser.add_argument("--check", action="store_true", help="check and send firing alerts")
    parser.add_argument("--dry-run", action="store_true", help="print instead of sending")
    parser.add_argument("--list", action="store_true", help="list alerts")
    parser.add_argument("--delete", type=int, help="delete alert by id")
    args = parser.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")
    load_env()
    conn = connect()

    if args.list:
        for row in conn.execute("SELECT * FROM alerts ORDER BY id"):
            print(dict(row))
        return 0

    if args.delete:
        conn.execute("DELETE FROM alerts WHERE id = ?", (args.delete,))
        conn.commit()
        print("deleted", args.delete)
        return 0

    fired = check_alerts(conn, dry_run=args.dry_run)
    print("fired:", fired)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
