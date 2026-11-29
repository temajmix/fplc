import sys
import time

import requests
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8")

URL = "https://funpay.com/lots/1906/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}


def probe(label, cookies=None, params=None, attempts=3):
    for attempt in range(1, attempts + 1):
        try:
            s = requests.Session()
            s.headers.update(HEADERS)
            if cookies:
                s.cookies.update(cookies)
            r = s.get(URL, params=params, timeout=30)
            soup = BeautifulSoup(r.text, "html.parser")
            price = soup.select_one(".tc-price")
            unit = soup.select_one(".tc-price .unit")
            print(f"{label}: status={r.status_code} "
                  f"price={price.get_text(' ', strip=True) if price else None} "
                  f"unit={unit.get_text(strip=True) if unit else None} "
                  f"cookies={s.cookies.get_dict()}")
            return
        except Exception as exc:  # noqa: BLE001
            print(f"{label}: attempt {attempt} failed: {type(exc).__name__}")
            time.sleep(3 * attempt)


probe("plain")
time.sleep(4)
probe("cookie cy=rub", cookies={"cy": "rub"})
time.sleep(4)
probe("cookie cy=RUB", cookies={"cy": "RUB"})
time.sleep(4)
probe("locale ru", params={"setlocale": "ru"})
