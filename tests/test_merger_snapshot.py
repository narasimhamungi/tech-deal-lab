import datetime as dt
import json
from types import SimpleNamespace

import pytest

from techdeal import merger as mg
from techdeal import snapshot
from techdeal.lbo.inputs import load_assumptions
from tests.conftest import companyfacts


@pytest.fixture
def acq():
    return mg.Acquirer("ACQ", "Acq Co", 100.0, "2026-09-30", 1000.0, "test", 8000.0, "test")


def test_accretion_and_breakeven(acq):
    _, ma = load_assumptions()
    m = mg.consequences(acq, 400.0, 10000.0, ma)
    assert m["new_shares"] == pytest.approx(ma.stock_pct * 10000 / 100)
    assert m["accretion"] == pytest.approx(m["pf_eps"] / m["eps_sa"] - 1)
    zero = mg.consequences(acq, 400.0, 10000.0, ma, synergies=m["breakeven"])
    assert zero["accretion"] == pytest.approx(0.0, abs=1e-12)


def test_all_cash_issues_no_shares(acq):
    _, ma = load_assumptions()
    m = mg.consequences(acq, 400.0, 10000.0, ma, stock_pct=0.0)
    assert m["new_shares"] == 0 and m["ownership"] == 1.0
    grid = mg.grid(acq, 400.0, 10000.0, ma)
    assert len(grid) == len(ma.grid_stock_pct) and len(grid[0]) == len(ma.grid_synergies)
    assert all(row[-1] > row[0] for row in grid)          # more synergies, more accretion


def test_pretax_needs_net_income():
    assert mg.pretax(80.0, 20.0) == 100.0 and mg.pretax(80.0, None) == 80.0
    with pytest.raises(mg.MergerError):
        mg.pretax(None, 5.0)


@pytest.mark.parametrize("expected, entity, ok", [
    ("Splunk Inc.", "SPLUNK INC", True), ("ANSYS, Inc.", "ANSYS INC", True),
    ("SailPoint Technologies Holdings, Inc.", "SailPoint Technologies Holdings, Inc.", True),
    ("Zendesk, Inc.", "Splunk Inc", False), ("Medallia, Inc.", None, False)])
def test_names_match(expected, entity, ok):
    assert snapshot.names_match(expected, entity) is ok


class FakeSec:
    """Returns the fixture company facts for every CIK; one ticker is unknown."""

    def ticker_map(self):
        return {t: i + 10 for i, t in enumerate(["DOCU", "CRM", "ADBE", "NOW"])}

    def company_facts(self, cik):
        return companyfacts()


def fake_price(ticker, as_of=None):
    return SimpleNamespace(ticker=ticker, last_close=50.0, as_of=dt.date(2025, 9, 30), high_52w=60.0, low_52w=40.0,
                           source="test")


def fake_price_summary(ticker, as_of=None):
    from techdeal.prices import PriceSummary
    return PriceSummary(ticker, 50.0, dt.date(2025, 9, 30), 60.0, 40.0, "test")


def test_take_and_load_snapshot(tmp_path):
    snap = snapshot.take(tmp_path, as_of=dt.date(2025, 10, 1), client=FakeSec(), price_fetch=fake_price_summary)
    assert set(snap["companies"]) == {"DOCU", "CRM", "ADBE", "NOW"}
    problems = snap["manifest"]["problems"]
    assert "WDAY: not in the SEC ticker map" in problems                      # comps missing from the fake map
    assert any("not 'Dayforce, Inc.'" in p for p in problems)                 # every fake CIK is the fixture company
    assert any(p.startswith("NUAN-2021") for p in problems)                   # fixture has no filings that early
    rec = snap["precedents"]["records"]["DAY-2025"]
    # announced 2025-08-21: the 10-Q filed 2025-09-05 is excluded, the 10-K/A filed 2025-06-01 is used
    assert rec["filed_by"] == "2025-08-20" and rec["ltm_end"] == "2025-01-31"
    assert rec["ltm"]["revenue"] == 1010
    loaded = snapshot.load(tmp_path)
    assert loaded["universe"]["target"] == "DOCU" and len(loaded["precedents"]["deals"]) == 20
    (tmp_path / "prices.json").write_text(json.dumps({"tampered": True}), encoding="utf-8")
    with pytest.raises(snapshot.SnapshotError, match="hash"):
        snapshot.load(tmp_path)


def test_missing_snapshot_explains_what_to_run(tmp_path):
    with pytest.raises(snapshot.SnapshotError, match="techdeal snapshot"):
        snapshot.load(tmp_path)
