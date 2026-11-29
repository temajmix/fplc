import logging
import time

import requests

from .config import HEADERS, REQUEST_RETRIES, REQUEST_TIMEOUT, RETRY_BACKOFF

log = logging.getLogger(__name__)


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    # FunPay keeps the display currency in the "cy" cookie; lowercase rub = RUB.
    session.cookies.set("cy", "rub")
    session.cookies.set("locale", "ru")
    return session


def fetch_html(url: str, session: requests.Session | None = None,
               retries: int = REQUEST_RETRIES) -> str:
    session = session or make_session()
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
            if response.status_code == 404:
                raise FileNotFoundError(url)
            response.raise_for_status()
            return response.text
        except FileNotFoundError:
            raise
        except Exception as error:  # noqa: BLE001 - retry on any transport error
            last_error = error
            log.warning("fetch %s failed (%s/%s): %s", url, attempt, retries, error)
            if attempt < retries:
                time.sleep(RETRY_BACKOFF * attempt)
    raise RuntimeError(f"could not fetch {url}") from last_error
