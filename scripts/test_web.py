import sqlite3
import sys
import time
from urllib.parse import quote

import requests

sys.stdout.reconfigure(encoding="utf-8")
BASE = "http://127.0.0.1:8010"


def wait_ready() -> None:
    for _ in range(40):
        try:
            if requests.get(BASE + "/health", timeout=2).status_code == 200:
                return
        except Exception:
            time.sleep(0.5)
    raise SystemExit("server is not ready")


def main() -> int:
    wait_ready()

    index = requests.get(BASE + "/", timeout=15)
    print("index:", index.status_code, "hero:", "Индекс рынка" in index.text,
          "movers:", "Движения рынка" in index.text, "cards:", index.text.count('class="card"'))

    category = requests.get(BASE + "/c/696", timeout=20)
    print("category:", category.status_code, "Genshin:", "Genshin Impact" in category.text,
          "segments:", category.text.count("<tr>"))

    conn = sqlite3.connect(r"A:\FPLC\data\market.db")
    cid, key = conn.execute(
        "SELECT category_id, segment_key FROM segment_stats ORDER BY id DESC LIMIT 1"
    ).fetchone()
    segment = requests.get(BASE + f"/c/{cid}/s/" + quote(key, safe=""), timeout=20)
    print("segment:", segment.status_code, "form:", 'name="threshold"' in segment.text,
          "history:", "История" in segment.text, "lots:", "Сейчас в продаже" in segment.text)

    overview = requests.get(BASE + "/api/overview", timeout=10).json()
    print("api overview:", len(overview), "categories")
    segments = requests.get(BASE + "/api/c/696/segments", timeout=10).json()
    print("api segments:", len(segments["segments"]))
    history = requests.get(BASE + f"/api/c/{cid}/s/" + quote(key, safe=""), timeout=10).json()
    print("api history:", len(history["history"]))

    payload = {"category_id": cid, "segment_key": key, "direction": "above",
               "threshold": "1", "chat_id": "smoke-test"}
    created = requests.post(BASE + "/alerts", data=payload, allow_redirects=False, timeout=10)
    row = conn.execute(
        "SELECT id FROM alerts WHERE chat_id = 'smoke-test' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    print("alert post:", created.status_code, "row:", bool(row))
    conn.execute("DELETE FROM alerts WHERE chat_id = 'smoke-test'")
    conn.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
