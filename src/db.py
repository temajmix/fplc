from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import Category, DB_PATH
from .parse import Lot

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    game TEXT NOT NULL,
    section TEXT NOT NULL,
    kind TEXT NOT NULL,
    url TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    category_id INTEGER NOT NULL,
    lots INTEGER NOT NULL,
    sellers INTEGER NOT NULL,
    min_price REAL,
    p25 REAL,
    median REAL,
    p75 REAL,
    max_price REAL,
    total_qty INTEGER NOT NULL DEFAULT 0,
    currency TEXT,
    new_lots INTEGER NOT NULL DEFAULT 0,
    gone_lots INTEGER NOT NULL DEFAULT 0,
    price_up INTEGER NOT NULL DEFAULT 0,
    price_down INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lots (
    category_id INTEGER NOT NULL,
    offer_id INTEGER NOT NULL,
    seller_id INTEGER,
    seller_name TEXT,
    seller_reviews INTEGER,
    seller_age TEXT,
    title TEXT,
    price REAL,
    first_price REAL,
    currency TEXT,
    qty INTEGER,
    online INTEGER NOT NULL DEFAULT 0,
    side TEXT,
    segment_key TEXT,
    segment_label TEXT,
    attrs_json TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (category_id, offer_id)
);

CREATE TABLE IF NOT EXISTS lot_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    category_id INTEGER NOT NULL,
    offer_id INTEGER NOT NULL,
    event TEXT NOT NULL,
    old_price REAL,
    new_price REAL
);

CREATE TABLE IF NOT EXISTS item_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    category_id INTEGER NOT NULL,
    item_key TEXT NOT NULL,
    title TEXT,
    quality TEXT,
    lots INTEGER NOT NULL,
    sellers INTEGER NOT NULL,
    min_price REAL,
    median REAL,
    max_price REAL
);

CREATE TABLE IF NOT EXISTS segment_stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    category_id INTEGER NOT NULL,
    segment_key TEXT NOT NULL,
    label TEXT,
    lots INTEGER NOT NULL,
    sellers INTEGER NOT NULL,
    min_price REAL,
    p25 REAL,
    median REAL,
    p75 REAL,
    max_price REAL,
    currency TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_ts TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    category_id INTEGER NOT NULL,
    segment_key TEXT NOT NULL,
    direction TEXT NOT NULL,
    threshold REAL NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    last_fired_ts TEXT
);

CREATE INDEX IF NOT EXISTS idx_alerts_active ON alerts(active);

CREATE INDEX IF NOT EXISTS idx_snapshots_cat_id ON snapshots(category_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_lots_cat_active ON lots(category_id, active);
CREATE INDEX IF NOT EXISTS idx_events_cat_ts ON lot_events(category_id, ts);
CREATE INDEX IF NOT EXISTS idx_item_stats_key ON item_stats(category_id, item_key, ts);
CREATE INDEX IF NOT EXISTS idx_segment_stats_key ON segment_stats(category_id, segment_key, ts);
"""

LOT_UPSERT = """
INSERT INTO lots (
    category_id, offer_id, seller_id, seller_name, seller_reviews, seller_age,
    title, price, first_price, currency, qty, online, side,
    segment_key, segment_label, attrs_json, first_seen, last_seen, active
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
ON CONFLICT(category_id, offer_id) DO UPDATE SET
    seller_id = excluded.seller_id,
    seller_name = excluded.seller_name,
    seller_reviews = excluded.seller_reviews,
    seller_age = excluded.seller_age,
    title = excluded.title,
    price = excluded.price,
    currency = excluded.currency,
    qty = excluded.qty,
    online = excluded.online,
    side = excluded.side,
    segment_key = excluded.segment_key,
    segment_label = excluded.segment_label,
    attrs_json = excluded.attrs_json,
    last_seen = excluded.last_seen,
    active = 1
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(lots)")}
    for column in ("side", "segment_key", "segment_label"):
        if column not in columns:
            conn.execute(f"ALTER TABLE lots ADD COLUMN {column} TEXT")
    conn.commit()
    return conn


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    data = sorted(values)
    if len(data) == 1:
        return data[0]
    position = (len(data) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(data) - 1)
    weight = position - lower
    return data[lower] * (1 - weight) + data[upper] * weight


def upsert_categories(conn: sqlite3.Connection, categories) -> None:
    conn.executemany(
        """
        INSERT INTO categories (id, game, section, kind, url)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            game = excluded.game,
            section = excluded.section,
            kind = excluded.kind,
            url = excluded.url
        """,
        [(c.id, c.game, c.section, c.kind, c.url) for c in categories],
    )
    conn.commit()


def save_snapshot(conn: sqlite3.Connection, category: Category, lots: list[Lot],
                  ts: str | None = None) -> dict:
    ts = ts or datetime.now(timezone.utc).isoformat(timespec="seconds")

    previous = {
        row["offer_id"]: row["price"]
        for row in conn.execute(
            "SELECT offer_id, price FROM lots WHERE category_id = ? AND active = 1",
            (category.id,),
        )
    }
    current = {lot.offer_id: lot for lot in lots}

    events: list[tuple] = []
    price_up = price_down = 0
    for offer_id, lot in current.items():
        old_price = previous.get(offer_id)
        if offer_id not in previous:
            events.append((ts, category.id, offer_id, "new", None, lot.price))
        elif old_price is not None and lot.price is not None and abs(old_price - lot.price) > 1e-9:
            direction = "up" if lot.price > old_price else "down"
            if direction == "up":
                price_up += 1
            else:
                price_down += 1
            events.append((ts, category.id, offer_id, direction, old_price, lot.price))

    gone = [offer_id for offer_id in previous if offer_id not in current]
    for offer_id in gone:
        events.append((ts, category.id, offer_id, "gone", previous[offer_id], None))

    prices = [lot.price for lot in lots if lot.price is not None and lot.price > 0]
    stats = {
        "ts": ts,
        "lots": len(lots),
        "sellers": len({
            lot.seller_id if lot.seller_id is not None else lot.seller_name
            for lot in lots
        }),
        "min_price": min(prices) if prices else None,
        "p25": quantile(prices, 0.25),
        "median": quantile(prices, 0.5),
        "p75": quantile(prices, 0.75),
        "max_price": max(prices) if prices else None,
        "total_qty": sum(lot.qty or 0 for lot in lots),
        "currency": lots[0].currency if lots else "",
        "new_lots": len(current) - len([lot for lot in lots if lot.offer_id in previous]),
        "gone_lots": len(gone),
        "price_up": price_up,
        "price_down": price_down,
    }

    rows = [
        (
            category.id, lot.offer_id, lot.seller_id, lot.seller_name,
            lot.seller_reviews, lot.seller_age, lot.title, lot.price,
            lot.price, lot.currency, lot.qty, int(lot.online), lot.side,
            lot.segment_key, lot.segment_label,
            json.dumps(lot.attrs, ensure_ascii=False), ts, ts,
        )
        for lot in lots
    ]

    with conn:
        conn.executemany(LOT_UPSERT, rows)
        if gone:
            conn.executemany(
                "UPDATE lots SET active = 0 WHERE category_id = ? AND offer_id = ?",
                [(category.id, offer_id) for offer_id in gone],
            )
        if events:
            conn.executemany(
                """
                INSERT INTO lot_events (ts, category_id, offer_id, event, old_price, new_price)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                events,
            )
        cursor = conn.execute(
            """
            INSERT INTO snapshots (
                ts, category_id, lots, sellers, min_price, p25, median, p75,
                max_price, total_qty, currency, new_lots, gone_lots, price_up, price_down
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts, category.id, stats["lots"], stats["sellers"], stats["min_price"],
                stats["p25"], stats["median"], stats["p75"], stats["max_price"],
                stats["total_qty"], stats["currency"], stats["new_lots"],
                stats["gone_lots"], stats["price_up"], stats["price_down"],
            ),
        )
        stats["snapshot_id"] = cursor.lastrowid

    return stats
