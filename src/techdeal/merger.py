"""Merger consequences for a strategic acquirer: pro forma EPS, accretion or
dilution, the synergies needed to break even, and a stock-mix by synergies
grid. Mirrors the Merger sheet of the workbook.

EPS basis: LTM pre-tax income (net income + income tax) taxed at one
normalised rate for both companies, so a one-off tax item in either
company's reported net income (a released valuation allowance, a one-time
charge) does not decide the answer. Synergies are at full run rate.
"""
from __future__ import annotations

from dataclasses import dataclass

from techdeal.lbo.inputs import MergerAssumptions


class MergerError(ValueError):
    pass


@dataclass(frozen=True)
class Acquirer:
    ticker: str
    name: str
    price: float
    price_as_of: str
    shares: float
    shares_source: str
    pretax_income: float
    pretax_source: str

    @classmethod
    def from_record(cls, rec: dict, price: dict) -> "Acquirer":
        ltm = rec["ltm"]
        if ltm.get("net_income") is None:
            raise MergerError(f"{rec['ticker']}: no LTM net income")
        pretax = ltm["net_income"] + (ltm.get("income_tax") or 0.0)
        prov = rec.get("provenance", {})
        return cls(rec["ticker"], rec["name"], float(price["last_close"]), str(price["as_of"]),
                   float(rec["shares"]["diluted"]), str(rec["shares"].get("basis", "")), float(pretax),
                   "; ".join(str(prov[k]) for k in ("net_income", "income_tax") if k in prov) or "net income + tax")


def pretax(net_income: float | None, income_tax: float | None) -> float:
    if net_income is None:
        raise MergerError("target has no LTM net income")
    return net_income + (income_tax or 0.0)


def consequences(acq: Acquirer, target_pretax: float, value: float, ma: MergerAssumptions,
                 stock_pct: float | None = None, synergies: float | None = None) -> dict:
    s = ma.stock_pct if stock_pct is None else stock_pct
    syn = ma.synergies if synergies is None else synergies
    t = ma.tax_rate
    stock = s * value
    new_shares = stock / acq.price
    cash = (1 - s) * value
    acq_e = acq.pretax_income * (1 - t)
    tgt_e = target_pretax * (1 - t)
    syn_at = syn * (1 - t)
    interest = cash * ma.debt_rate * (1 - t)
    amort = value * ma.intangibles_pct / ma.intangibles_life * (1 - t)
    pf_e = acq_e + tgt_e + syn_at - interest - amort
    eps_sa = acq_e / acq.shares
    pf_shares = acq.shares + new_shares
    pf_eps = pf_e / pf_shares
    return {
        "value": value, "stock": stock, "new_shares": new_shares, "cash": cash, "acq_e": acq_e, "tgt_e": tgt_e,
        "syn": syn_at, "interest": interest, "amort": amort, "pf_e": pf_e, "eps_sa": eps_sa, "pf_shares": pf_shares,
        "pf_eps": pf_eps, "accretion": pf_eps / eps_sa - 1,
        "breakeven": (eps_sa * pf_shares - (pf_e - syn_at)) / (1 - t), "ownership": acq.shares / pf_shares,
    }


def grid(acq: Acquirer, target_pretax: float, value: float, ma: MergerAssumptions) -> list[list[float]]:
    return [[consequences(acq, target_pretax, value, ma, s, syn)["accretion"] for syn in ma.grid_synergies]
            for s in ma.grid_stock_pct]
