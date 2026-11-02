"""Daily closes for the last year: Yahoo's chart endpoint (no key), with
Tiingo as the fallback when MDL_TIINGO_API_KEY is set. Cached on disk."""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

import requests

from techdeal.settings import CACHE_DIR, TIINGO_API_KEY

YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
TIINGO_URL = "https://api.tiingo.com/tiingo/daily/{ticker}/prices"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


@dataclass(frozen=True)
class PriceSummary:
    ticker: str
    last_close: float
    as_of: dt.date
    high_52w: float
    low_52w: float
    source: str


def summarise(ticker: str, closes: list[tuple[dt.date, float]], source: str,
              as_of: dt.date | None = None) -> PriceSummary:
    """Last close on or before as_of, with the 52-week range ending there."""
    closes = [(d, c) for d, c in closes if c is not None and (as_of is None or d <= as_of)]
    if not closes:
        raise ValueError(f"no closes for {ticker} on or before {as_of}")
    closes.sort()
    last_date, last = closes[-1]
    window = [c for d, c in closes if d > last_date - dt.timedelta(days=365)]
    return PriceSummary(ticker, float(last), last_date, float(max(window)), float(min(window)), source)


def parse_yahoo(payload: dict) -> list[tuple[dt.date, float]]:
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise ValueError(f"Yahoo chart error: {(payload.get('chart') or {}).get('error')}")
    r = result[0]
    stamps = r.get("timestamp") or []
    closes = ((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    return [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), c) for t, c in zip(stamps, closes)]


def parse_tiingo(payload: list) -> list[tuple[dt.date, float]]:
    return [(dt.date.fromisoformat(row["date"][:10]), row.get("close")) for row in payload]


def fetch_summary(ticker: str, cache_dir: Path = CACHE_DIR / "prices", session: requests.Session | None = None,
                  refresh: bool = False, as_of: dt.date | None = None) -> PriceSummary:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    session = session or requests.Session()
    path = cache_dir / f"yahoo_{ticker}.json"
    errors = []
    try:
        if path.exists() and not refresh:
            payload = json.loads(path.read_text(encoding="utf-8"))
        else:
            resp = session.get(YAHOO_URL.format(ticker=ticker), params={"range": "1y", "interval": "1d"},
                               headers={"User-Agent": BROWSER_UA}, timeout=30)
            resp.raise_for_status()
            payload = resp.json()
            path.write_text(json.dumps(payload), encoding="utf-8")
        return summarise(ticker, parse_yahoo(payload), "Yahoo chart API", as_of)
    except Exception as exc:  # noqa: BLE001  (fall back to Tiingo)
        errors.append(f"yahoo: {exc}")
    if TIINGO_API_KEY:
        start = ((as_of or dt.date.today()) - dt.timedelta(days=380)).isoformat()
        resp = session.get(TIINGO_URL.format(ticker=ticker), params={"startDate": start, "token": TIINGO_API_KEY},
                           timeout=30)
        resp.raise_for_status()
        return summarise(ticker, parse_tiingo(resp.json()), "Tiingo", as_of)
    raise RuntimeError(f"no price source worked for {ticker}: {errors}")
