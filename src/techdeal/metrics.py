"""Company records from EDGAR facts: LTM income-statement and cash-flow
items, the balance sheet at the LTM date, share counts, three fiscal years
of history and the citation behind every number. $ in millions, shares in
millions. Derived metrics (EBITDA, EV, multiples) are computed in comps.py
and again by formulas in the workbook, not stored here."""
from __future__ import annotations

import datetime as dt

from techdeal import xbrl

MM = 1e6
HISTORY_FIELDS = ("revenue", "gross_profit", "operating_income", "net_income", "d_and_a", "sbc", "cfo", "capex",
                  "capitalized_software")


class MetricsError(ValueError):
    pass


def _iso(d):
    return d.isoformat() if d else None


def company_record(ticker: str, cik: int, facts: dict, concepts: dict, name: str | None = None,
                   fiscal_year_end: str | None = None, filed_by: dt.date | None = None) -> dict:
    """filed_by: keep only facts filed on or before this date (point in time)."""
    dur = {k: xbrl.series(facts, chain, unit="shares" if k == "diluted_shares_weighted" else "USD", filed_by=filed_by)
           for k, chain in concepts["duration"].items()}
    inst = {k: xbrl.series(facts, chain, filed_by=filed_by) for k, chain in concepts["instant"].items()}

    revenue = xbrl.ltm(dur["revenue"])
    if revenue is None:
        raise MetricsError(f"{ticker}: no revenue series to build an LTM from")
    end = revenue.end
    ltm, provenance, flags = {}, {"revenue": revenue.cite()}, []
    for key, facts_k in dur.items():
        if key == "diluted_shares_weighted":
            continue
        value = revenue if key == "revenue" else xbrl.ltm(facts_k, as_of_end=end)
        if value is None or value.end != end:
            ltm[key] = None
            if key in ("operating_income", "d_and_a", "cfo"):
                flags.append(f"no LTM {key} ending {end}")
            continue
        ltm[key] = value.value / MM
        provenance[key] = value.cite()

    prior = xbrl.ltm(dur["revenue"], as_of_end=end - dt.timedelta(days=300))
    prior_ok = prior is not None and abs((prior.end - xbrl._one_year_before(end)).days) <= 10
    if not prior_ok:
        flags.append("no revenue LTM one year earlier; growth not computed")

    balance = {}
    for key, facts_k in inst.items():
        f = xbrl.instant(facts_k, on=end)
        if f is not None and (end - f.end).days <= 100:
            balance[key] = f.value / MM
            provenance[f"balance.{key}"] = f.cite()
        else:
            balance[key] = None
    if balance.get("debt_total") is not None:
        debt, debt_basis = balance["debt_total"], "total debt concept"
    else:
        parts = [balance.get("debt_current"), balance.get("debt_noncurrent")]
        debt = sum(p for p in parts if p is not None)
        debt_basis = "current + non-current debt" if any(p is not None for p in parts) else "no debt reported"
    balance["debt"] = debt
    if balance.get("equity") is None and balance.get("total_assets") is not None \
            and balance.get("total_liabilities") is not None:
        balance["equity"] = balance["total_assets"] - balance["total_liabilities"]
        provenance["balance.equity"] = "total assets - total liabilities"
    provenance["balance.debt_basis"] = debt_basis

    shares_out = None
    for concept in concepts["dei_instant"]["shares_outstanding"]:
        shares_out = xbrl.instant_total(facts, concept, filed_by=filed_by)
        if shares_out is not None:
            break
    weighted = xbrl.latest_quarter(dur["diluted_shares_weighted"], as_of_end=end)
    candidates = {}
    if shares_out is not None:
        candidates["cover page shares outstanding (all classes)"] = shares_out.value / MM
        provenance["shares.outstanding"] = shares_out.cite()
    if weighted is not None:
        candidates["weighted diluted shares, latest quarter"] = weighted.value / MM
        provenance["shares.weighted_diluted"] = weighted.cite()
    if not candidates:
        raise MetricsError(f"{ticker}: no share count")
    basis = max(candidates, key=candidates.get)  # the larger count is the conservative (diluted) one

    history = {}
    for f in xbrl.fiscal_years(dur["revenue"], 3, as_of_end=end):
        row = {}
        for key in HISTORY_FIELDS:
            match = [x for x in dur[key] if x.end == f.end and x.is_annual]
            row[key] = match[-1].value / MM if match else None
        history[f.end.isoformat()] = row

    return {
        "ticker": ticker, "cik": cik, "name": name or facts.get("entityName", ticker),
        "fiscal_year_end": fiscal_year_end, "ltm_end": _iso(end), "filed_by": _iso(filed_by),
        "ltm": ltm,
        "ltm_prior_revenue": prior.value / MM if prior_ok else None,
        "balance": balance,
        "shares": {"diluted": candidates[basis], "basis": basis, **{k: v for k, v in candidates.items()}},
        "history": history,
        "flags": flags,
        "provenance": provenance,
    }
