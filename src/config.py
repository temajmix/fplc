from dataclasses import dataclass
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
REPORTS_DIR = ROOT / "reports"
DB_PATH = DATA_DIR / "market.db"
PUBLIC_URL = os.environ.get("FPLC_PUBLIC_URL", "http://127.0.0.1:8010").rstrip("/")
SITE_URL = os.environ.get("FPLC_SITE_URL", "https://temajmix.github.io/fplc").rstrip("/")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

REQUEST_TIMEOUT = 40
REQUEST_RETRIES = 4
RETRY_BACKOFF = 6.0
RATE_LIMIT_SECONDS = 5.0


@dataclass(frozen=True)
class Category:
    id: int
    game: str
    section: str
    kind: str  # "lots" | "chips"

    @property
    def url(self) -> str:
        return f"https://funpay.com/{self.kind}/{self.id}/"

    @property
    def slug(self) -> str:
        return f"{self.game} / {self.section}"


CATEGORIES = (
    Category(1906, "Counter-Strike 2", "Skins", "lots"),
    Category(967, "Brawl Stars", "Gems", "lots"),
    Category(972, "Clash of Clans", "Gems", "lots"),
    Category(401, "Roblox", "Accounts", "lots"),
    Category(696, "Genshin Impact", "Accounts", "lots"),
)

CATEGORY_BY_ID = {category.id: category for category in CATEGORIES}
