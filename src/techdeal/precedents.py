"""Precedent transactions.

config/precedents.csv holds only what the announcement states: date, buyer,
target, offer price per share, consideration, the headline value and
whether it was quoted as equity or enterprise value (many releases say only
"valued at"), the stated premium and its reference price, and the source.
Everything else is computed from the target's own filings as they stood the
day before the announcement (point in time): diluted shares, net debt, LTM
revenue and adjusted EBITDA.

The implied value is reconciled to the headline. A gap above 10% usually
means the share count is wrong (dual-class shares, a large option overhang,
a buyback after the last filing), so those deals are reported but kept out
of the multiples statistics.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from techdeal.comps import derive

COLUMNS = ["deal_id", "announced", "acquirer", "acquirer_type", "target", "target_ticker", "target_cik",
           "offer_price", "consideration", "headline_value_bn", "headline_basis", "premium_pct",
           "premium_reference", "source_url", "source_type", "source_note"]
BASES = ("equity", "enterprise", "unspecified")
RECONCILE_TOLERANCE = 0.10


class PrecedentError(ValueError):
    pass


def load(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise PrecedentError(f"precedents.csv missing columns {missing}")
    problems = []
    for i, row in df.iterrows():
        tag = row["deal_id"] or f"row {i + 2}"
        if not row["source_url"].startswith("https://"):
            problems.append(f"{tag}: every deal needs an https source_url")
        try:
            dt.date.fromisoformat(row["announced"])
        except ValueError:
            problems.append(f"{tag}: announced must be YYYY-MM-DD")
        try:
            if float(row["offer_price"]) <= 0:
                raise ValueError
        except ValueError:
            problems.append(f"{tag}: offer_price must be a positive number")
        if not row["target_cik"].isdigit():
            problems.append(f"{tag}: target_cik must be the numeric SEC CIK")
        if row["headline_basis"] not in BASES:
            problems.append(f"{tag}: headline_basis must be one of {BASES}")
        if row["acquirer_type"] not in ("sponsor", "strategic"):
            problems.append(f"{tag}: acquirer_type must be sponsor or strategic")
        if row["premium_pct"]:
            try:
                float(row["premium_pct"])
            except ValueError:
                problems.append(f"{tag}: premium_pct must be a fraction such as 0.30")
    if df["deal_id"].duplicated().any():
        problems.append("duplicate deal_id")
    if problems:
        raise PrecedentError("; ".join(problems))
    df["announced"] = pd.to_datetime(df["announced"]).dt.date
    df["offer_price"] = df["offer_price"].astype(float)
    df["target_cik"] = df["target_cik"].astype(int)
    df["headline_value_bn"] = pd.to_numeric(df["headline_value_bn"], errors="coerce")
    df["premium_pct"] = pd.to_numeric(df["premium_pct"], errors="coerce")
    return df


def cutoff(announced: dt.date) -> dt.date:
    """Facts filed before the announcement day are what the market knew."""
    return announced - dt.timedelta(days=1)


def reconcile(implied_equity: float | None, implied_ev: float | None, headline: float | None,
              basis: str) -> tuple[float | None, str]:
    """Gap between the implied value and the headline, on the headline's basis.
    For an unspecified basis the nearer of equity value and EV is used."""
    if not headline or implied_equity is None or implied_ev is None:
        return None, "no headline value"
    gaps = {"equity": implied_equity / headline - 1, "enterprise": implied_ev / headline - 1}
    used = basis if basis in gaps else min(gaps, key=lambda k: abs(gaps[k]))
    return gaps[used], used


def deal_metrics(deal: dict | pd.Series, record: dict) -> dict:
    m = derive(record, float(deal["offer_price"]))
    headline = float(deal["headline_value_bn"]) * 1000 if pd.notna(deal["headline_value_bn"]) else None
    gap, compared_with = reconcile(m["market_cap"], m["ev"], headline, deal["headline_basis"])
    reconciles = gap is not None and abs(gap) <= RECONCILE_TOLERANCE
    # EV from the announced value itself: the market's own number, used as a check on what excluding the
    # unreconciled deals does to the statistics. An equity (or nearer-to-equity) headline adds net debt.
    headline_ev = None if headline is None else (headline if compared_with == "enterprise"
                                                 else headline + (m["net_debt"] or 0.0))
    announced = deal["announced"]
    return {
        "deal_id": deal["deal_id"], "announced": announced if isinstance(announced, str) else announced.isoformat(),
        "acquirer": deal["acquirer"], "acquirer_type": deal["acquirer_type"], "target": deal["target"],
        "offer_price": float(deal["offer_price"]), "consideration": deal["consideration"],
        "ltm_end": record["ltm_end"], "filed_by": record.get("filed_by"),
        "diluted_shares": m["shares"], "debt": m["debt"], "cash_and_investments": m["cash_and_investments"],
        "implied_equity": m["market_cap"], "net_debt": m["net_debt"], "implied_ev": m["ev"],
        "ltm_revenue": m["revenue"], "prior_revenue": record.get("ltm_prior_revenue"),
        "revenue_growth": m["revenue_growth"],
        "ltm_operating_income": record["ltm"].get("operating_income"), "ltm_d_and_a": record["ltm"].get("d_and_a"),
        "ltm_sbc": record["ltm"].get("sbc"), "ltm_adj_ebitda": m["adj_ebitda"],
        "ev_revenue": m["ev_revenue"], "ev_adj_ebitda": m["ev_adj_ebitda"],
        "headline_value": headline, "headline_basis": deal["headline_basis"], "compared_with": compared_with,
        "headline_gap": gap, "reconciles": reconciles, "headline_ev": headline_ev,
        "ev_revenue_headline": headline_ev / m["revenue"] if headline_ev and m["revenue"] else None,
        "premium_pct": float(deal["premium_pct"]) if pd.notna(deal["premium_pct"]) else None,
        "premium_reference": deal["premium_reference"], "source_url": deal["source_url"],
        "source_type": deal["source_type"],
    }


def metrics_table(deals: list[dict], records: dict[str, dict]) -> pd.DataFrame:
    rows = [deal_metrics(d, records[d["deal_id"]]) for d in deals if d["deal_id"] in records]
    return pd.DataFrame(rows).set_index("deal_id") if rows else pd.DataFrame()


def stats(table: pd.DataFrame) -> pd.DataFrame:
    """Quartiles of the multiples over reconciled deals, and of the stated
    premiums over every deal that states one."""
    out = {}
    used = table[table["reconciles"]] if len(table) else table
    for col in ("ev_revenue", "ev_adj_ebitda"):
        s = pd.to_numeric(used[col], errors="coerce").dropna() if len(used) else pd.Series(dtype=float)
        out[col] = _quart(s)
    s = pd.to_numeric(table["premium_pct"], errors="coerce").dropna() if len(table) else pd.Series(dtype=float)
    out["premium_pct"] = _quart(s)
    return pd.DataFrame(out).T


def headline_check(table: pd.DataFrame) -> dict:
    """EV / revenue quartiles on every deal at its announced value, beside the reconciled-only statistic, and the
    direction of the gaps that excluded the others: if they all fall on one side, the exclusion is not neutral."""
    if not len(table):
        return {}
    all_h = pd.to_numeric(table["ev_revenue_headline"], errors="coerce").dropna()
    out_h = pd.to_numeric(table.loc[~table["reconciles"], "ev_revenue_headline"], errors="coerce").dropna()
    gaps = pd.to_numeric(table.loc[~table["reconciles"], "headline_gap"], errors="coerce").dropna()
    return {"all_deals": _quart(all_h), "excluded_deals": _quart(out_h),
            "excluded_gap_min": float(gaps.min()) if len(gaps) else None,
            "excluded_gap_max": float(gaps.max()) if len(gaps) else None,
            "excluded_all_below": bool(len(gaps) and (gaps < 0).all())}


def _quart(s: pd.Series) -> dict:
    if s.empty:
        return {"n": 0, "p25": None, "median": None, "p75": None, "mean": None}
    return {"n": len(s), "p25": s.quantile(0.25), "median": s.quantile(0.5), "p75": s.quantile(0.75), "mean": s.mean()}
