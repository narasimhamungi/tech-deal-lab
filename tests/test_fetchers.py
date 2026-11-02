"""SEC and price clients against fake HTTP sessions (no network)."""
import datetime as dt

import pytest

from techdeal import edgar, prices


class Resp:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Session:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return self.responses.pop(0)


def test_sec_client_needs_an_identifying_user_agent(tmp_path):
    with pytest.raises(ValueError, match="TECHDEAL_SEC_USER_AGENT"):
        edgar.SecClient(user_agent="", cache_dir=tmp_path)
    with pytest.raises(ValueError):
        edgar.SecClient(user_agent="no email here", cache_dir=tmp_path)


def test_sec_client_retries_and_caches(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar.time, "sleep", lambda s: None)
    payload = {"0": {"cik_str": 1261333, "ticker": "docu", "title": "DocuSign"}}
    s = Session([Resp(429, {}), Resp(200, payload)])
    c = edgar.SecClient(user_agent="Test User test@example.com", cache_dir=tmp_path, session=s)
    assert c.ticker_map() == {"DOCU": 1261333}
    assert len(s.calls) == 2 and s.calls[0][1]["headers"]["User-Agent"] == "Test User test@example.com"
    c2 = edgar.SecClient(user_agent="Test User test@example.com", cache_dir=tmp_path, session=Session([]))
    assert c2.ticker_map() == {"DOCU": 1261333}            # served from the cache


def test_sec_client_gives_up(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar.time, "sleep", lambda s: None)
    c = edgar.SecClient(user_agent="T t@example.com", cache_dir=tmp_path, session=Session([Resp(503, {})] * 5))
    with pytest.raises(RuntimeError, match="kept refusing"):
        c.company_facts(1)


def yahoo(closes):
    stamps = [int(dt.datetime(2026, 1, 1, 21, tzinfo=dt.timezone.utc).timestamp()) + 86400 * i
              for i in range(len(closes))]
    return {"chart": {"result": [{"timestamp": stamps, "indicators": {"quote": [{"close": closes}]}}], "error": None}}


def test_parse_and_summarise_yahoo():
    rows = prices.parse_yahoo(yahoo([10.0, None, 12.0, 11.0]))
    s = prices.summarise("X", rows, "Yahoo")
    assert s.last_close == 11.0 and s.high_52w == 12.0 and s.low_52w == 10.0 and s.as_of == dt.date(2026, 1, 4)
    s = prices.summarise("X", rows, "Yahoo", as_of=dt.date(2026, 1, 3))
    assert s.last_close == 12.0
    with pytest.raises(ValueError):
        prices.parse_yahoo({"chart": {"result": None, "error": {"code": "Not Found"}}})


def test_fetch_falls_back_to_tiingo(tmp_path, monkeypatch):
    monkeypatch.setattr(prices, "TIINGO_API_KEY", "k")
    tiingo = [{"date": "2026-01-02T00:00:00.000Z", "close": 5.0}, {"date": "2026-01-05T00:00:00.000Z", "close": 6.0}]
    s = Session([Resp(404, {}), Resp(200, tiingo)])
    out = prices.fetch_summary("X", cache_dir=tmp_path, session=s)
    assert out.source == "Tiingo" and out.last_close == 6.0
