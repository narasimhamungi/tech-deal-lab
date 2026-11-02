"""SEC EDGAR client: ticker-to-CIK map, company facts and submissions.

The SEC asks for an identifying User-Agent ("Name email") and at most ten
requests per second; this client sends the first and stays under the second.
Responses are cached on disk, so a rebuild never refetches what it has.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from techdeal.settings import CACHE_DIR, SEC_USER_AGENT

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"


class SecClient:
    def __init__(self, user_agent: str = SEC_USER_AGENT, cache_dir: Path = CACHE_DIR / "sec",
                 session: requests.Session | None = None, min_interval: float = 0.15, refresh: bool = False):
        if not user_agent or "@" not in user_agent:
            raise ValueError("set TECHDEAL_SEC_USER_AGENT to 'Your Name your@email' (SEC fair-access policy)")
        self.session = session or requests.Session()
        self.headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval, self.refresh = min_interval, refresh
        self._last = 0.0

    def get_json(self, url: str, cache_name: str) -> dict:
        path = self.cache_dir / cache_name
        if path.exists() and not self.refresh:
            return json.loads(path.read_text(encoding="utf-8"))
        for attempt in range(1, 6):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            resp = self.session.get(url, headers=self.headers, timeout=60)
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(min(60, 2 ** attempt))
                continue
            resp.raise_for_status()
            data = resp.json()
            path.write_text(json.dumps(data), encoding="utf-8")
            return data
        raise RuntimeError(f"SEC kept refusing {url}")

    def ticker_map(self) -> dict[str, int]:
        raw = self.get_json(TICKERS_URL, "company_tickers.json")
        return {row["ticker"].upper(): int(row["cik_str"]) for row in raw.values()}

    def company_facts(self, cik: int) -> dict:
        return self.get_json(FACTS_URL.format(cik=cik), f"companyfacts_{cik:010d}.json")

    def submissions(self, cik: int) -> dict:
        return self.get_json(SUBMISSIONS_URL.format(cik=cik), f"submissions_{cik:010d}.json")
