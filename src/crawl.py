from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timezone

from . import config
from .db import connect, save_snapshot, upsert_categories
from .fetch import fetch_html, make_session
from .parse import parse_lots
from .segments import save_segment_stats, segment_for

log = logging.getLogger("fplc.crawl")


def crawl_category(conn, session, category, save_raw: bool = False) -> dict:
    log.info("fetching %s", category.url)
    html = fetch_html(category.url, session)
    all_lots = parse_lots(html)
    lots = [lot for lot in all_lots if lot.side == "sell"]
    log.info("parsed %s lots (%s on sale)", len(all_lots), len(lots))
    if not lots:
        raise RuntimeError(f"no sale lots parsed for {category.slug}")

    for lot in lots:
        lot.segment_key, lot.segment_label = segment_for(category.id, lot)

    if save_raw:
        config.RAW_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = config.RAW_DIR / f"{category.id}-{stamp}.html"
        path.write_text(html, encoding="utf-8")
        log.info("saved raw html: %s", path)

    stats = save_snapshot(conn, category, lots)
    stats["segments"] = save_segment_stats(conn, category.id, lots, stats["ts"])
    log.info("saved snapshot #%s for %s", stats["snapshot_id"], category.slug)
    return stats


def money(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture FunPay category snapshots")
    parser.add_argument("--all", action="store_true", help="crawl every configured category")
    parser.add_argument("--category", type=int, action="append", default=[],
                        help="category id, repeatable")
    parser.add_argument("--save-raw", action="store_true", help="keep downloaded HTML")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.stdout.reconfigure(encoding="utf-8")

    if args.all:
        categories = list(config.CATEGORIES)
    elif args.category:
        unknown = [cid for cid in args.category if cid not in config.CATEGORY_BY_ID]
        if unknown:
            parser.error(f"unknown category ids: {unknown}")
        categories = [config.CATEGORY_BY_ID[cid] for cid in args.category]
    else:
        parser.error("pass --all or --category <id>")

    conn = connect()
    upsert_categories(conn, config.CATEGORIES)
    session = make_session()

    total = len(categories)
    succeeded = 0
    failed = []
    for index, category in enumerate(categories, start=1):
        try:
            stats = crawl_category(conn, session, category, save_raw=args.save_raw)
            succeeded += 1
            print(
                f"[{category.id}] {category.slug}: "
                f"lots={stats['lots']} sellers={stats['sellers']} "
                f"median={money(stats['median'])} {stats['currency']} "
                f"new={stats['new_lots']} gone={stats['gone_lots']} "
                f"up={stats['price_up']} down={stats['price_down']} "
                f"segments={stats.get('segments', 0)}"
            )
        except Exception as error:  # noqa: BLE001 - one bad category must not stop the run
            failed.append(category)
            log.error("category %s failed: %s", category.slug, error)
        if index < total:
            time.sleep(config.RATE_LIMIT_SECONDS)

    if failed:
        print("failed categories:", ", ".join(category.slug for category in failed))

    return 0 if succeeded else 1


if __name__ == "__main__":
    raise SystemExit(main())
