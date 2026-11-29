import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8")

URL = "https://funpay.com/lots/1906/"  # CS2 Skins
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)

resp = requests.get(URL, headers=HEADERS, timeout=30)
print("status:", resp.status_code, "bytes:", len(resp.content))
html = resp.text
(raw_dir / "1906.html").write_text(html, encoding="utf-8")

soup = BeautifulSoup(html, "html.parser")
items = soup.select(".tc-item")
print("tc-item found:", len(items))

for node in items[:3]:
    print("-" * 60)
    print("tag:", node.name)
    print("attrs:", {k: (v if k != "class" else v) for k, v in node.attrs.items()})
    text = " | ".join(t.strip() for t in node.stripped_strings)
    print("text:", text[:400])

price = items[0].select_one(".tc-price") if items else None
if price:
    print("price attrs:", price.attrs)
    print("price text:", price.get_text(" ", strip=True))
    print("price html:", str(price)[:300])

for sel in [".tc-desc-text", ".tc-seller", ".tc-amount", ".tc-date", ".tc-title"]:
    node = items[0].select_one(sel) if items else None
    print(sel, "->", node.get_text(" ", strip=True)[:120] if node else None)
