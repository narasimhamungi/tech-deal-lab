"""Trading comparables: derived metrics, multiples, quartiles, a
growth-based regression, and the target value they imply.

Quartiles use linear interpolation (pandas' default), which is what Excel's
QUARTILE/PERCENTILE return, so the workbook's formulas reproduce these
numbers exactly. Multiples on negative or zero EBITDA are not meaningful and
are left blank rather than included as negatives.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MULTIPLES = ("ev_revenue", "ev_adj_ebitda")


def derive(rec: dict, price: float | None) -> dict:
    ltm, bal = rec["ltm"], rec["balance"]
    rev = ltm["revenue"]
    oi, da, sbc = ltm.get("operating_income"), ltm.get("d_and_a"), ltm.get("sbc")
    ebitda = oi + da if oi is not None and da is not None else None
    adj = ebitda + (sbc or 0.0) if ebitda is not None else None
    capex = (ltm.get("capex") or 0.0) + (ltm.get("capitalized_software") or 0.0)
    fcf = ltm["cfo"] - capex if ltm.get("cfo") is not None else None
    prior = rec.get("ltm_prior_revenue")
    growth = rev / prior - 1 if prior else None
    cash = (bal.get("cash") or 0.0) + (bal.get("st_investments") or 0.0)
    net_debt = (bal.get("debt") or 0.0) - cash
    shares = rec["shares"]["diluted"]
    mkt_cap = price * shares if price else None
    ev = mkt_cap + net_debt if mkt_cap is not None else None
    ev_rev = ev / rev if ev is not None and rev else None
    ev_adj = ev / adj if ev is not None and adj and adj > 0 else None
    return {
        "ticker": rec["ticker"], "name": rec["name"], "ltm_end": rec["ltm_end"], "price": price, "shares": shares,
        "prior_revenue": prior, "operating_income": oi, "d_and_a": da, "sbc": sbc, "cfo": ltm.get("cfo"),
        "capex_total": capex,
        "market_cap": mkt_cap, "debt": bal.get("debt") or 0.0, "cash_and_investments": cash, "net_debt": net_debt,
        "ev": ev, "revenue": rev, "revenue_growth": growth, "ebitda": ebitda, "adj_ebitda": adj,
        "adj_ebitda_margin": adj / rev if adj is not None and rev else None,
        "fcf": fcf, "fcf_margin": fcf / rev if fcf is not None and rev else None,
        "sbc_pct_revenue": sbc / rev if sbc is not None and rev else None,
        "ev_revenue": ev_rev, "ev_adj_ebitda": ev_adj,
        "growth_adj_ev_revenue": ev_rev / (growth * 100) if ev_rev and growth and growth > 0 else None,
        "rule_of_40": (growth + fcf / rev) * 100 if growth is not None and fcf is not None and rev else None,
    }


def comps_table(records: dict[str, dict], prices: dict[str, dict], tickers: list[str]) -> pd.DataFrame:
    rows = [derive(records[t], (prices.get(t) or {}).get("last_close")) for t in tickers if t in records]
    return pd.DataFrame(rows).set_index("ticker")


def quartiles(table: pd.DataFrame, columns=MULTIPLES) -> pd.DataFrame:
    out = {}
    for col in columns:
        s = pd.to_numeric(table[col], errors="coerce").dropna()
        out[col] = {"n": len(s), "p25": s.quantile(0.25), "median": s.quantile(0.5), "p75": s.quantile(0.75),
                    "mean": s.mean()}
    return pd.DataFrame(out).T


def growth_regression(table: pd.DataFrame) -> dict:
    """EV/revenue against revenue growth (in %): the usual software-valuation lens."""
    df = table[["ev_revenue", "revenue_growth"]].apply(pd.to_numeric, errors="coerce").dropna()
    x, y = df["revenue_growth"].to_numpy() * 100, df["ev_revenue"].to_numpy()
    if len(df) < 3:
        return {"n": len(df), "slope": None, "intercept": None, "r2": None}
    slope, intercept = np.polyfit(x, y, 1)
    pred = intercept + slope * x
    ss_res, ss_tot = float(np.sum((y - pred) ** 2)), float(np.sum((y - y.mean()) ** 2))
    return {"n": len(df), "slope": float(slope), "intercept": float(intercept),
            "r2": 1 - ss_res / ss_tot if ss_tot else None}


def implied_per_share(target: dict, multiple: float, metric: str) -> float | None:
    base = target["revenue"] if metric == "ev_revenue" else target["adj_ebitda"]
    if base is None or multiple is None or (metric == "ev_adj_ebitda" and base <= 0):
        return None
    return (multiple * base - target["net_debt"]) / target["shares"]


def implied_ranges(target: dict, stats: pd.DataFrame, label: str) -> list[dict]:
    rows = []
    for metric in MULTIPLES:
        if metric not in stats.index or not stats.loc[metric, "n"]:
            continue
        lo = implied_per_share(target, stats.loc[metric, "p25"], metric)
        hi = implied_per_share(target, stats.loc[metric, "p75"], metric)
        mid = implied_per_share(target, stats.loc[metric, "median"], metric)
        if lo is None or hi is None:
            continue
        rows.append({"method": f"{label}: {'EV / revenue' if metric == 'ev_revenue' else 'EV / adj. EBITDA'}",
                     "low": min(lo, hi), "high": max(lo, hi), "mid": mid,
                     "basis": f"25th-75th percentile, n={int(stats.loc[metric, 'n'])}"})
    return rows
