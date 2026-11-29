import re
import urllib.request

URL = "https://funpay.com/lots/967/"  # Brawl Stars Gems
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}

req = urllib.request.Request(URL, headers=HEADERS)
with urllib.request.urlopen(req, timeout=25) as resp:
    html = resp.read().decode("utf-8", "ignore")

print("status ok, bytes:", len(html))
print("tc-item count:", html.count("tc-item"))
print("tc-price count:", html.count("tc-price"))

prices = re.findall(r'tc-price[^>]*>\s*([^<]+?)\s*<', html)
print("prices sample:", prices[:8])

titles = re.findall(r'tc-desc-text[^>]*>\s*([^<]+?)\s*<', html)
print("titles sample:", titles[:3])

sellers = re.findall(r'tc-seller[^>]*>\s*([^<]+?)\s*<', html)
print("sellers sample:", sellers[:5])
