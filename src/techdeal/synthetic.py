"""A synthetic snapshot with the same structure as a live one, for tests,
CI and offline runs of the full pipeline. Every company, ticker, deal and
number here is invented; the workbook and memo built from it carry a
SYNTHETIC banner. Tickers end in X so they cannot be mistaken for real ones.
"""
from __future__ import annotations

import datetime as dt

import numpy as np

AS_OF = "2026-09-30"
LTM_END = "2026-07-31"
SYNTHETIC_NOTE = "SYNTHETIC DATA - invented companies and deals for testing; not a valuation of any real company"


def record(ticker: str, name: str, ltm_end: str, revenue: float, growth: float | None, oi_margin: float,
           da_pct: float, sbc_pct: float, cfo_margin: float, capex_pct: float, cash: float, debt: float,
           shares: float, book_equity: float, tax_rate: float = 0.21, filed_by: str | None = None) -> dict:
    oi = revenue * oi_margin
    pretax = oi + 0.02 * cash
    tax = max(0.0, pretax) * tax_rate
    ltm = {
        "revenue": revenue, "cost_of_revenue": revenue * 0.2, "gross_profit": revenue * 0.8,
        "operating_income": oi, "net_income": pretax - tax, "d_and_a": revenue * da_pct, "sbc": revenue * sbc_pct,
        "cfo": revenue * cfo_margin, "capex": revenue * capex_pct * 0.6, "capitalized_software": revenue * capex_pct * 0.4,
        "interest_expense": debt * 0.05, "income_tax": tax,
    }
    end = dt.date.fromisoformat(ltm_end)
    last_fy = end.year if end.month > 1 else end.year - 1   # fiscal years end on 31 January
    history = {}
    for years_back in (2, 1, 0):
        scale = (1 + (growth or 0.0)) ** (-years_back - 0.5)
        fy_end = dt.date(last_fy - years_back, 1, 31).isoformat()
        history[fy_end] = {k: (ltm[k] * scale if ltm[k] is not None else None)
                           for k in ("revenue", "gross_profit", "operating_income", "net_income", "d_and_a", "sbc",
                                     "cfo", "capex", "capitalized_software")}
    return {
        "ticker": ticker, "cik": 0, "name": name, "fiscal_year_end": "0131", "ltm_end": ltm_end, "filed_by": filed_by,
        "ltm": ltm, "ltm_prior_revenue": revenue / (1 + growth) if growth is not None else None,
        "balance": {"cash": cash * 0.6, "st_investments": cash * 0.4, "debt_total": debt, "debt_current": None,
                    "debt_noncurrent": None, "total_assets": book_equity + debt + revenue * 0.6,
                    "total_liabilities": debt + revenue * 0.6, "equity": book_equity, "debt": debt},
        "shares": {"diluted": shares, "basis": "synthetic"},
        "history": history, "flags": [], "provenance": {"revenue": "synthetic"},
    }


def snapshot(seed: int = 7) -> dict:
    rng = np.random.default_rng(seed)
    companies, prices = {}, {}
    target = record("TGTX", "Synthetic Target (illustrative)", LTM_END, 3000.0, 0.071, 0.083, 0.033, 0.20,
                    0.32, 0.03, 1000.0, 0.0, 205.0, 2000.0)
    acquirer = record("ACQX", "Synthetic Acquirer (illustrative)", LTM_END, 40000.0, 0.09, 0.20, 0.08, 0.075,
                      0.33, 0.02, 15000.0, 9000.0, 960.0, 60000.0)
    companies["TGTX"], companies["ACQX"] = target, acquirer
    prices["TGTX"] = {"last_close": 75.0, "as_of": AS_OF, "high_52w": 99.0, "low_52w": 62.0, "source": "synthetic"}
    prices["ACQX"] = {"last_close": 260.0, "as_of": AS_OF, "high_52w": 330.0, "low_52w": 225.0, "source": "synthetic"}
    comps = ["ACQX"]
    for i in range(1, 15):
        t = f"CMP{i:02d}X"
        rev = float(rng.uniform(1500, 12000))
        growth = float(rng.uniform(0.02, 0.30))
        oi_m = float(rng.uniform(-0.08, 0.28))
        sbc = float(rng.uniform(0.08, 0.30))
        da = float(rng.uniform(0.02, 0.06))
        cfo_m = max(0.05, oi_m + sbc + da - 0.02 + float(rng.normal(0, 0.03)))
        adj_margin = oi_m + da + sbc
        ev_rev = max(1.5, 1.0 + 24 * growth + 6 * adj_margin + float(rng.normal(0, 1.2)))
        shares = float(rng.uniform(80, 700))
        cash, debt = float(rng.uniform(300, 4000)), float(rng.choice([0.0, rng.uniform(500, 3000)]))
        price = (ev_rev * rev - debt + cash) / shares
        companies[t] = record(t, f"Synthetic Comp {i:02d}", LTM_END, rev, growth if i != 14 else None, oi_m, da, sbc,
                              cfo_m, 0.03, cash, debt, shares, rev * 0.8)
        prices[t] = {"last_close": round(price, 2), "as_of": AS_OF, "high_52w": round(price * 1.3, 2),
                     "low_52w": round(price * 0.75, 2), "source": "synthetic"}
        comps.append(t)
    deals, deal_records = [], {}
    for i in range(1, 13):
        did = f"SYN-D{i:02d}"
        announced = dt.date(2021 + (i % 5), 1 + (i * 5) % 12, 10)
        rev = float(rng.uniform(800, 6000))
        growth = float(rng.uniform(0.05, 0.35))
        oi_m, sbc, da = float(rng.uniform(-0.10, 0.20)), float(rng.uniform(0.10, 0.28)), float(rng.uniform(0.02, 0.05))
        shares = float(rng.uniform(80, 300))
        cash, debt = float(rng.uniform(200, 2000)), float(rng.choice([0.0, rng.uniform(300, 1500)]))
        ev = max(2.5, 2 + 22 * growth + float(rng.normal(0, 1.5))) * rev
        offer = round((ev - debt + cash) / shares, 2)
        ltm_end = (announced - dt.timedelta(days=70)).isoformat()
        rec = record(f"DL{i:02d}X", f"Synthetic Deal Target {i:02d}", ltm_end, rev, growth, oi_m, da, sbc, 0.25, 0.03,
                     cash, debt, shares, rev * 0.7, filed_by=(announced - dt.timedelta(days=1)).isoformat())
        basis = ["equity", "enterprise", "unspecified"][i % 3]
        headline = (ev if basis == "enterprise" else offer * shares) / 1000 * (1.03 if i != 5 else 1.35)
        deals.append({
            "deal_id": did, "announced": announced.isoformat(), "acquirer": "Synthetic Sponsor" if i % 3 else
            "Synthetic Strategic", "acquirer_type": "sponsor" if i % 3 else "strategic",
            "target": f"Synthetic Deal Target {i:02d}", "target_ticker": f"DL{i:02d}X", "target_cik": 0,
            "offer_price": offer, "consideration": "cash", "headline_value_bn": round(headline, 2),
            "headline_basis": basis, "premium_pct": round(float(rng.uniform(0.15, 0.60)), 2) if i != 7 else None,
            "premium_reference": "synthetic", "source_url": "https://example.com/synthetic",
            "source_type": "synthetic", "source_note": "synthetic",
        })
        deal_records[did] = rec
    return {
        "manifest": {"as_of": AS_OF, "synthetic": True, "note": SYNTHETIC_NOTE, "created_at": AS_OF,
                     "sources": {"filings": "synthetic", "prices": "synthetic"}},
        "universe": {"target": "TGTX", "acquirer": "ACQX", "comps": comps},
        "companies": companies, "prices": prices,
        "precedents": {"deals": deals, "records": deal_records},
    }
