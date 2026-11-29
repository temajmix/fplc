from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup

SITE = Path(__file__).resolve().parent.parent / "site"
errors = []
pages = list(SITE.rglob("*.html"))

for page in pages:
    soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
    for tag, attr in (("a", "href"), ("link", "href"), ("script", "src"), ("img", "src")):
        for node in soup.find_all(tag):
            href = node.get(attr)
            if not href or href.startswith(("http://", "https://", "mailto:", "#", "javascript:", "/")):
                continue
            clean = unquote(href.split("#")[0].split("?")[0])
            target = (page.parent / clean).resolve()
            if clean.endswith("/"):
                target = target / "index.html"
            if not target.exists():
                errors.append((str(page.relative_to(SITE)), href))

index = (SITE / "index.html").read_text(encoding="utf-8")
print("pages:", len(pages))
print("index bytes:", len(index))
print("has how-to:", "Как этим пользоваться" in index)
print("has movers:", "Движения рынка" in index)
print("cards:", index.count('class="card"'))
print("link errors:", len(errors))
for error in errors[:15]:
    print(" ", error)
if errors:
    raise SystemExit(1)
