"""Valuation summary ($ per share) by method: the football field. Mirrors the
Football sheet of the workbook."""
from __future__ import annotations

import pandas as pd

from techdeal.lbo.inputs import Target


def per_share(t: Target, multiple: float | None, metric: float | None) -> float | None:
    if multiple is None or metric is None or pd.isna(multiple):
        return None
    return (multiple * metric - t.debt + t.cash) / t.shares


def football(t: Target, comps_stats: pd.DataFrame, prec_stats: pd.DataFrame, afford: dict[float, float],
             irr_band: tuple[float, float]) -> list[dict]:
    def q(stats, metric, stat):
        try:
            v = stats.loc[metric, stat]
        except KeyError:
            return None
        return None if v is None or pd.isna(v) else float(v)

    rows = [
        ("52-week trading range", t.low_52w, t.high_52w, "Share price history"),
        ("Trading comps: EV / LTM revenue", per_share(t, q(comps_stats, "ev_revenue", "p25"), t.revenue),
         per_share(t, q(comps_stats, "ev_revenue", "p75"), t.revenue), "Comps quartiles x target LTM revenue"),
        ("Trading comps: EV / LTM adj. EBITDA", per_share(t, q(comps_stats, "ev_adj_ebitda", "p25"), t.adj_ebitda),
         per_share(t, q(comps_stats, "ev_adj_ebitda", "p75"), t.adj_ebitda), "Comps quartiles x target LTM adj. EBITDA"),
        ("Precedents: EV / LTM revenue", per_share(t, q(prec_stats, "ev_revenue", "p25"), t.revenue),
         per_share(t, q(prec_stats, "ev_revenue", "p75"), t.revenue), "Reconciled precedents"),
        ("Precedents: EV / LTM adj. EBITDA", per_share(t, q(prec_stats, "ev_adj_ebitda", "p25"), t.adj_ebitda),
         per_share(t, q(prec_stats, "ev_adj_ebitda", "p75"), t.adj_ebitda), "Reconciled precedents"),
        ("Precedent premiums",
         t.price * (1 + q(prec_stats, "premium_pct", "p25")) if q(prec_stats, "premium_pct", "p25") is not None else None,
         t.price * (1 + q(prec_stats, "premium_pct", "p75")) if q(prec_stats, "premium_pct", "p75") is not None else None,
         "Stated premiums (mixed reference prices)"),
        ("LBO at the target IRR band", afford[irr_band[1]], afford[irr_band[0]], "Sponsor affordability, base case"),
    ]
    out = []
    for method, a, b, basis in rows:
        if a is None or b is None:
            out.append({"method": method, "low": None, "high": None, "mid": None, "basis": basis})
        else:
            lo, hi = min(a, b), max(a, b)
            out.append({"method": method, "low": lo, "high": hi, "mid": (lo + hi) / 2, "basis": basis})
    return out
