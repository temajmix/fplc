import sys

import requests
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8")

URL = "https://funpay.com/lots/1906/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}

s = requests.Session()
s.headers.update(HEADERS)
r = s.get(URL, timeout=30)
print("cookies:", s.cookies.get_dict())
print("status:", r.status_code)

soup = BeautifulSoup(r.text, "html.parser")
item = soup.select_one(".tc-item")
print("=" * 70)
print(item.prettify()[:3000])

print("=" * 70)
for cookie in ({"cy": "rub"}, {"currency": "rub"}, {"cy": "1"}):
    s2 = requests.Session()
    s2.headers.update(HEADERS)
    s2.cookies.update(cookie)
    r2 = s2.get(URL, timeout=30)
    soup2 = BeautifulSoup(r2.text, "html.parser")
    price = soup2.select_one(".tc-price")
    cur = soup2.select_one(".tc-price .unit")
    print(cookie, "->", price.get_text(" ", strip=True) if price else None,
          "| unit:", cur.get_text(strip=True) if cur else None)
