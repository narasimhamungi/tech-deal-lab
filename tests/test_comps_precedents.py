import datetime as dt

import numpy as np
import pandas as pd
import pytest

from techdeal import comps, precedents
from techdeal.settings import CONFIG_DIR


def rec(revenue=1000.0, prior=800.0, oi=100.0, da=50.0, sbc=150.0, cfo=280.0, capex=30.0, cash=500.0, debt=200.0,
        shares=100.0):
    return {"ticker": "T", "name": "T Co", "ltm_end": "2026-06-30", "ltm_prior_revenue": prior,
            "ltm": {"revenue": revenue, "operating_income": oi, "d_and_a": da, "sbc": sbc, "cfo": cfo,
                    "capex": capex, "capitalized_software": None},
            "balance": {"cash": cash, "st_investments": None, "debt": debt}, "shares": {"diluted": shares}}


def test_derive():
    m = comps.derive(rec(), 50.0)
    assert m["market_cap"] == 5000 and m["ev"] == 4700
    assert m["revenue_growth"] == pytest.approx(0.25)
    assert m["adj_ebitda"] == 300 and m["ev_adj_ebitda"] == pytest.approx(4700 / 300)
    assert m["fcf_margin"] == pytest.approx(0.25)
    assert m["rule_of_40"] == pytest.approx(50.0)
    assert m["growth_adj_ev_revenue"] == pytest.approx(4.7 / 25)


def test_negative_ebitda_and_missing_inputs_are_not_meaningful():
    m = comps.derive(rec(oi=-400.0), 50.0)
    assert m["adj_ebitda"] < 0 and m["ev_adj_ebitda"] is None
    m = comps.derive(rec(da=None, prior=None), 50.0)
    assert m["adj_ebitda"] is None and m["revenue_growth"] is None and m["rule_of_40"] is None


def test_quartiles_match_excel_linear_interpolation():
    df = pd.DataFrame({"ev_revenue": [2.0, 9.0, 4.0, 7.0, 3.0], "ev_adj_ebitda": [10, None, 30, 20, 40]})
    q = comps.quartiles(df)
    assert q.loc["ev_revenue", "p25"] == np.percentile([2, 9, 4, 7, 3], 25)
    assert q.loc["ev_adj_ebitda", "n"] == 4 and q.loc["ev_adj_ebitda", "median"] == 25


def test_regression_recovers_a_line():
    df = pd.DataFrame({"revenue_growth": [0.1, 0.2, 0.3, None], "ev_revenue": [3.0, 5.0, 7.0, 9.0]})
    r = comps.growth_regression(df)
    assert r["n"] == 3 and r["slope"] == pytest.approx(0.2) and r["intercept"] == pytest.approx(1.0)
    assert r["r2"] == pytest.approx(1.0)


def test_the_curated_precedents_file():
    df = precedents.load(CONFIG_DIR / "precedents.csv")
    assert 18 <= len(df) <= 25
    assert df["source_url"].str.startswith("https://").all()
    assert df["deal_id"].is_unique
    assert set(df["headline_basis"]) <= set(precedents.BASES)
    assert (df["target_cik"] > 0).all()
    assert df["announced"].min() >= dt.date(2019, 1, 1)
    premiums = df["premium_pct"].dropna()
    assert ((premiums > 0) & (premiums < 1.5)).all()


@pytest.mark.parametrize("change, message", [
    ({"source_url": "http://example.com"}, "https source_url"),
    ({"headline_basis": "market"}, "headline_basis"),
    ({"target_cik": "ABC"}, "numeric SEC CIK"),
    ({"announced": "21/04/2024"}, "YYYY-MM-DD"),
])
def test_bad_rows_are_rejected(tmp_path, change, message):
    df = pd.read_csv(CONFIG_DIR / "precedents.csv", dtype=str, keep_default_na=False)
    for k, v in change.items():
        df.loc[0, k] = v
    path = tmp_path / "p.csv"
    df.to_csv(path, index=False)
    with pytest.raises(precedents.PrecedentError, match=message):
        precedents.load(path)


def test_reconcile_bases():
    assert precedents.reconcile(100, 110, 100, "equity") == (0.0, "equity")
    assert precedents.reconcile(100, 110, 100, "enterprise")[1] == "enterprise"
    assert precedents.reconcile(100, 111, 110, "unspecified") == (pytest.approx(111 / 110 - 1), "enterprise")
    assert precedents.reconcile(100, 110, None, "equity") == (None, "no headline value")


def test_cutoff_is_the_day_before():
    assert precedents.cutoff(dt.date(2024, 4, 24)) == dt.date(2024, 4, 23)


def test_stats_keep_unreconciled_deals_out(snap):
    table = precedents.metrics_table(snap["precedents"]["deals"], snap["precedents"]["records"])
    assert (~table["reconciles"]).sum() == 1                       # the synthetic deal with a 35% headline gap
    stats = precedents.stats(table)
    assert stats.loc["ev_revenue", "n"] == table["reconciles"].sum()
    assert stats.loc["premium_pct", "n"] == table["premium_pct"].notna().sum()
