from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

CURRENCY_BY_SYMBOL = {"₽": "RUB", "€": "EUR", "$": "USD", "£": "GBP"}
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass
class Lot:
    offer_id: int
    seller_id: int | None
    seller_name: str
    seller_reviews: int | None
    seller_age: str
    title: str
    price: float | None
    currency: str
    qty: int | None
    online: bool
    side: str
    attrs: dict[str, str] = field(default_factory=dict)
    segment_key: str = ""
    segment_label: str = ""


def _int_or_none(text: str | None) -> int | None:
    if not text:
        return None
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None


def _float_or_none(text: str | None) -> float | None:
    if not text:
        return None
    match = NUMBER_RE.search(text.replace(" ", ""))
    if not match:
        return None
    return float(match.group(0).replace(",", "."))


def _clean_title(text: str, attrs: dict[str, str]) -> str:
    lowered = text.lower()
    cut = len(text)
    for key, value in attrs.items():
        if not key.startswith("data-f-") or not value:
            continue
        index = lowered.find(", " + value.lower())
        if index != -1:
            cut = min(cut, index)
    return text[:cut].strip().rstrip(",").strip()


def _trade_side(attrs: dict[str, str], raw_title: str) -> str:
    for key in ("data-f-type2", "data-f-type"):
        value = (attrs.get(key) or "").strip().lower()
        if value == "продажа":
            return "sell"
        if value == "покупка":
            return "buy"
        if value == "аренда":
            return "rent"
    lowered = raw_title.lower()
    if "куплю" in lowered or "покупка" in lowered or "выкуп" in lowered:
        return "buy"
    return "sell"


def _extract_price(node) -> tuple[float | None, str]:
    price_node = node.select_one(".tc-price")
    if price_node is None:
        return None, ""
    raw = price_node.get("data-s")
    price = _float_or_none(raw) if raw else None
    if price is None:
        price = _float_or_none(price_node.get_text(" ", strip=True))
    unit_node = price_node.select_one(".unit")
    unit = unit_node.get_text(strip=True) if unit_node else ""
    return price, CURRENCY_BY_SYMBOL.get(unit, unit)


def _extract_offer_id(href: str) -> int | None:
    query = parse_qs(urlparse(href).query)
    value = query.get("id", [None])[0]
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def parse_lots(html: str) -> list[Lot]:
    soup = BeautifulSoup(html, "html.parser")
    lots: dict[int, Lot] = {}

    for node in soup.select("a.tc-item"):
        offer_id = _extract_offer_id(node.get("href", ""))
        if offer_id is None or offer_id in lots:
            continue

        attrs = {
            key: value
            for key, value in node.attrs.items()
            if key.startswith("data-f-") and isinstance(value, str)
        }

        desc = node.select_one(".tc-desc-text")
        raw_title = desc.get_text(" ", strip=True) if desc else ""
        title = _clean_title(raw_title, attrs) if raw_title else ""

        seller_node = node.select_one(".media-user-name")
        seller_name = seller_node.get_text(" ", strip=True) if seller_node else ""

        reviews_node = node.select_one(".rating-mini-count")
        reviews = _int_or_none(reviews_node.get_text(" ", strip=True)) if reviews_node else None

        age_node = node.select_one(".media-user-info")
        seller_age = age_node.get_text(" ", strip=True) if age_node else ""

        qty_node = node.select_one(".tc-amount")
        qty = _int_or_none(qty_node.get_text(" ", strip=True)) if qty_node else None

        price, currency = _extract_price(node)
        seller_id = _int_or_none(node.get("data-user"))

        lots[offer_id] = Lot(
            offer_id=offer_id,
            seller_id=seller_id,
            seller_name=seller_name,
            seller_reviews=reviews,
            seller_age=seller_age,
            title=title,
            price=price,
            currency=currency,
            qty=qty,
            online=node.get("data-online") == "1",
            side=_trade_side(attrs, raw_title),
            attrs=attrs,
        )

    return list(lots.values())
