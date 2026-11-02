"""Python replica of the workbook's LBO.

Same inputs, same order of operations, same conventions as the formulas in
workbook.py, written independently so the cross-check means something:

* interest accrues on opening balances, so there is no circularity;
* PF EBITDA = adjusted EBITDA (operating income + D&A + stock comp) less the
  cash compensation that replaces stock comp after the take-private; debt
  is sized, covenants are tested and the exit is priced on PF EBITDA;
* the term loan amortises 1% a year and a share of the cash above the
  minimum sweeps it; the revolver funds any shortfall below minimum cash;
* the covenant is a maximum net leverage: closing leverage with a fixed
  EBITDA cushion, rounded to 0.25x (Excel ROUND semantics), stepping down
  each year;
* equity receives nothing until exit, so IRR = MOIC^(1/5) - 1 exactly.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from techdeal.lbo.inputs import YEARS, Assumptions, Case, Target

NO_EBITDA_LEVERAGE = 99.0  # sentinel used when PF EBITDA <= 0 (same in the workbook)


def xl_round(x: float, digits: int = 0) -> float:
    """Excel ROUND: halves round away from zero (Python's round is banker's)."""
    m = 10 ** digits
    return math.copysign(math.floor(abs(x) * m + 0.5) / m, x)


@dataclass(frozen=True)
class Transaction:
    offer_price: float
    equity_purchase: float
    ev: float
    adj_ebitda_ltm: float
    pf_ebitda_ltm: float
    entry_pf_multiple: float
    entry_adj_multiple: float
    entry_ev_revenue: float
    tlb: float
    notes: float
    revolver: float
    adv_fee: float
    fin_fee: float
    cash_used: float
    equity: float
    uses: float
    sources: float
    goodwill: float
    noa: float


def transaction(t: Target, a: Assumptions, tlb_multiple: float | None = None) -> Transaction:
    tlb_m = a.tlb_multiple if tlb_multiple is None else tlb_multiple
    offer = t.price * (1 + a.premium)
    eq_purchase = offer * t.shares
    ev = eq_purchase + t.debt - t.cash
    adj = t.adj_ebitda
    pf = adj - a.cc_pct * t.revenue
    if pf <= 0:
        raise ValueError(f"{t.ticker}: PF EBITDA is not positive; debt cannot be sized on it")
    tlb, notes, revolver = tlb_m * pf, a.notes_multiple * pf, 0.0
    adv, fin = a.adv_fee_pct * ev, a.fin_fee_pct * (tlb + notes + revolver)
    cash_used = t.cash - a.min_cash
    uses = eq_purchase + t.debt + adv + fin
    equity = uses - (tlb + notes + revolver + cash_used)
    sources = tlb + notes + revolver + cash_used + equity
    return Transaction(offer, eq_purchase, ev, adj, pf, ev / pf, ev / adj if adj > 0 else float("nan"),
                       ev / t.revenue, tlb, notes, revolver, adv, fin, cash_used, equity, uses, sources,
                       eq_purchase - t.book_equity, t.book_equity - t.cash + t.debt)


@dataclass
class Run:
    case: str
    tx: Transaction
    rows: dict[str, list[float | None]] = field(default_factory=dict)
    exit_multiple: float = 0.0
    exit_ev: float = 0.0
    exit_net_debt: float = 0.0
    exit_equity: float = 0.0
    mip: float = 0.0
    sponsor_exit: float = 0.0
    moic: float = 0.0
    irr: float = 0.0

    def row(self, key: str) -> list[float | None]:
        return self.rows[key]

    @property
    def min_headroom(self) -> float:
        return min(self.rows["headroom"][1:])

    @property
    def breach_years(self) -> list[int]:
        return [y for y in range(1, YEARS + 1) if self.rows["breach"][y]]

    @property
    def max_net_leverage(self) -> float:
        return max(self.rows["net_leverage"][1:])


def irr_from(sponsor_exit: float, equity: float) -> float:
    return -1.0 if sponsor_exit <= 0 else (sponsor_exit / equity) ** (1 / YEARS) - 1


def sponsor_proceeds(exit_equity: float, equity: float, mip_pct: float) -> tuple[float, float]:
    mip = mip_pct * max(0.0, exit_equity - equity)
    return mip, exit_equity - mip


def run(t: Target, a: Assumptions, case_key: str, covenant: list[float] | None = None,
        tlb_multiple: float | None = None) -> Run:
    """One model instance. covenant: maximum net leverage for years 1..5
    before any refinancing reset (None leaves the covenant rows empty)."""
    case = a.cases[case_key]
    tx = transaction(t, a, tlb_multiple)
    n = YEARS + 1
    r: dict[str, list] = {k: [None] * n for k in ROW_KEYS}

    adj_m0 = tx.adj_ebitda_ltm / t.revenue
    r["revenue"][0] = t.revenue
    r["adj_ebitda"][0] = tx.adj_ebitda_ltm
    r["pf_ebitda"][0] = tx.pf_ebitda_ltm
    r["cash"][0] = a.min_cash
    r["rev_bal"][0], r["tlb_bal"][0], r["notes_bal"][0] = tx.revolver, tx.tlb, tx.notes
    r["noa"][0], r["goodwill"][0], r["dff"][0] = tx.noa, tx.goodwill, tx.fin_fee
    r["equity_bv"][0] = tx.equity - tx.adv_fee

    for y in range(1, n):
        refi_on = case.refinancing and y >= a.refi_year
        rev = r["revenue"][y - 1] * (1 + case.growth[y - 1])
        adj_margin = adj_m0 + case.margin_change[y - 1]
        adj = rev * adj_margin
        cc = a.cc_pct * rev
        pf = adj - cc
        da = a.da_pct * rev
        ebit = pf - da
        base = a.base_rate[y - 1]
        r_rev = base + a.rev_spread
        r_tlb = base + a.tlb_spread + (a.refi_step_up if refi_on else 0.0)
        rev_open, tlb_open, notes_open, cash_open = (r["rev_bal"][y - 1], r["tlb_bal"][y - 1],
                                                     r["notes_bal"][y - 1], r["cash"][y - 1])
        int_rev = rev_open * r_rev
        commit = (a.rev_commitment - rev_open) * a.rev_fee
        int_tlb = tlb_open * r_tlb
        int_notes = notes_open * a.notes_coupon
        int_inc = cash_open * a.cash_yield
        net_int = int_rev + commit + int_tlb + int_notes - int_inc
        fee_amort = tx.fin_fee / a.fee_amort_years if y <= a.fee_amort_years else 0.0
        amend_fee = a.refi_fee_pct * tlb_open if (case.refinancing and y == a.refi_year) else 0.0
        ebt = ebit - net_int - fee_amort - amend_fee
        tax = max(0.0, ebt) * a.tax_rate
        ni = ebt - tax
        d_nwc = a.nwc_pct * (rev - r["revenue"][y - 1])
        cfo = ni + da + fee_amort - d_nwc
        capex = a.capex_pct * rev
        fcf = cfo - capex
        mand = min(tlb_open, a.tlb_amort_pct * tx.tlb)
        pre = cash_open + fcf - mand
        draw = max(0.0, min(a.rev_commitment - rev_open, a.min_cash - pre))
        repay = min(rev_open, max(0.0, pre - a.min_cash))
        rev_bal = rev_open + draw - repay
        post = pre + draw - repay
        avail = max(0.0, post - a.min_cash)
        sweep = min(tlb_open - mand, a.sweep_pct * avail)
        tlb_bal = tlb_open - mand - sweep
        notes_bal = notes_open
        cash = post - sweep
        total_debt = rev_bal + tlb_bal + notes_bal
        net_debt = total_debt - cash
        net_lev = net_debt / pf if pf > 0 else NO_EBITDA_LEVERAGE
        noa = r["noa"][y - 1] + capex - da + d_nwc
        goodwill = r["goodwill"][y - 1]
        dff = r["dff"][y - 1] - fee_amort
        equity_bv = r["equity_bv"][y - 1] + ni
        assets = cash + noa + goodwill + dff
        le = total_debt + equity_bv
        values = dict(
            growth=case.growth[y - 1], revenue=rev, adj_margin=adj_margin, adj_ebitda=adj, cash_comp=cc,
            pf_ebitda=pf, pf_margin=pf / rev, d_and_a=da, ebit=ebit, base_rate=base, rate_revolver=r_rev,
            rate_tlb=r_tlb, int_revolver=int_rev, commitment_fee=commit, int_tlb=int_tlb, int_notes=int_notes,
            int_income=int_inc, net_interest=net_int, fee_amort=fee_amort, amend_fee=amend_fee, ebt=ebt, tax=tax,
            net_income=ni, d_nwc=d_nwc, cfo=cfo, capex=capex, fcf=fcf, mandatory=mand, pre_cash=pre, draw=draw,
            repay=repay, rev_bal=rev_bal, post_revolver=post, available=avail, sweep=sweep, tlb_bal=tlb_bal,
            notes_bal=notes_bal, cash=cash, total_debt=total_debt, net_debt=net_debt, net_leverage=net_lev,
            total_leverage=total_debt / pf if pf > 0 else NO_EBITDA_LEVERAGE,
            coverage=pf / net_int if net_int > 0 else None, liquidity=cash + a.rev_commitment - rev_bal,
            noa=noa, goodwill=goodwill, dff=dff, equity_bv=equity_bv, total_assets=assets, total_le=le,
            bs_check=assets - le,
        )
        for k, v in values.items():
            r[k][y] = v

    r["total_debt"][0] = tx.revolver + tx.tlb + tx.notes
    r["net_debt"][0] = r["total_debt"][0] - a.min_cash
    r["net_leverage"][0] = r["net_debt"][0] / tx.pf_ebitda_ltm
    r["total_leverage"][0] = r["total_debt"][0] / tx.pf_ebitda_ltm
    r["total_assets"][0] = a.min_cash + tx.noa + tx.goodwill + tx.fin_fee
    r["total_le"][0] = r["total_debt"][0] + r["equity_bv"][0]
    r["bs_check"][0] = r["total_assets"][0] - r["total_le"][0]

    if covenant is not None:
        for y in range(1, n):
            reset = a.refi_cov_reset if (case.refinancing and y >= a.refi_year) else 0.0
            cov = covenant[y - 1] + reset
            pf, nd = r["pf_ebitda"][y], r["net_debt"][y]
            r["cov_max"][y] = cov
            r["headroom"][y] = 1 - nd / (cov * pf) if pf > 0 else -1.0
            r["breach"][y] = 1 if r["net_leverage"][y] > cov else 0

    out = Run(case_key, tx, r)
    out.exit_multiple = tx.entry_pf_multiple if a.exit_multiple is None else a.exit_multiple
    out.exit_ev = out.exit_multiple * r["pf_ebitda"][YEARS]
    out.exit_net_debt = r["net_debt"][YEARS]
    out.exit_equity = out.exit_ev - out.exit_net_debt
    out.mip, out.sponsor_exit = sponsor_proceeds(out.exit_equity, tx.equity, a.mip_pct)
    out.moic = out.sponsor_exit / tx.equity
    out.irr = irr_from(out.sponsor_exit, tx.equity)
    r["equity_cf"][0] = -tx.equity
    for y in range(1, n):
        r["equity_cf"][y] = out.sponsor_exit if y == YEARS else 0.0
    return out


ROW_KEYS = (
    "growth", "revenue", "adj_margin", "adj_ebitda", "cash_comp", "pf_ebitda", "pf_margin", "d_and_a", "ebit",
    "base_rate", "rate_revolver", "rate_tlb", "int_revolver", "commitment_fee", "int_tlb", "int_notes",
    "int_income", "net_interest", "fee_amort", "amend_fee", "ebt", "tax", "net_income", "d_nwc", "cfo", "capex",
    "fcf", "mandatory", "pre_cash", "draw", "repay", "rev_bal", "post_revolver", "available", "sweep", "tlb_bal",
    "notes_bal", "cash", "total_debt", "net_debt", "net_leverage", "total_leverage", "coverage", "liquidity",
    "cov_max", "headroom", "breach", "noa", "goodwill", "dff", "equity_bv", "total_assets", "total_le", "bs_check",
    "equity_cf",
)


def covenant_schedule(base: Run, a: Assumptions) -> list[float]:
    """Maximum net leverage by year: closing net leverage with the EBITDA
    cushion, rounded to the nearest 0.25x, less the annual step-down."""
    opening = xl_round(base.rows["net_leverage"][0] / (1 - a.cov_cushion) * 4) / 4
    return [opening - a.cov_step_down * (y - 1) for y in range(1, YEARS + 1)]


@dataclass
class Results:
    base: Run
    downside: Run
    refi: Run
    covenant: list[float]
    leverage: dict[float, Run]
    entry_multiples: list[float]
    exit_multiples: list[float]
    entry_prices: list[float]
    irr_grid: list[list[float | None]]
    moic_grid: list[list[float | None]]
    lev_irr_grid: list[list[float]]
    affordability: dict[float, float]

    @property
    def cases(self) -> dict[str, Run]:
        return {"base": self.base, "downside": self.downside, "refi": self.refi}


def grid_cell(base: Run, a: Assumptions, t: Target, entry_m: float, exit_m: float) -> tuple[float | None, float | None]:
    """IRR and MOIC for one entry/exit pair. Debt is sized on PF EBITDA, so a
    different entry price changes only the equity cheque (and the advisory
    fee on EV); the operating and debt paths are unchanged."""
    tx = base.tx
    equity = tx.equity + (entry_m - tx.entry_pf_multiple) * tx.pf_ebitda_ltm * (1 + a.adv_fee_pct)
    if equity <= 0:
        return None, None
    exit_equity = exit_m * base.rows["pf_ebitda"][YEARS] - base.rows["net_debt"][YEARS]
    _, sponsor = sponsor_proceeds(exit_equity, equity, a.mip_pct)
    return irr_from(sponsor, equity), sponsor / equity


def price_for_irr(base: Run, a: Assumptions, t: Target, irr: float) -> float:
    """Highest offer price per share that still earns `irr`, holding the
    exit multiple and the debt package fixed."""
    tx = base.tx
    growth = (1 + irr) ** YEARS
    equity = base.exit_equity * (1 - a.mip_pct) / (growth - a.mip_pct)
    debt = tx.tlb + tx.notes + tx.revolver
    ev = (equity - tx.fin_fee + debt - a.min_cash) / (1 + a.adv_fee_pct)
    return (ev - t.debt + t.cash) / t.shares


def run_all(t: Target, a: Assumptions) -> Results:
    base0 = run(t, a, "base")
    cov = covenant_schedule(base0, a)
    base = run(t, a, "base", cov)
    downside = run(t, a, "downside", cov)
    refi = run(t, a, "refi", cov)
    leverage = {a.tlb_multiple + s: run(t, a, "base", cov, a.tlb_multiple + s) for s in a.tlb_steps}
    entry = [base.tx.entry_pf_multiple + s for s in a.multiple_steps]
    exits = [base.exit_multiple + s for s in a.multiple_steps]
    prices = [(m * base.tx.pf_ebitda_ltm - t.debt + t.cash) / t.shares for m in entry]
    irr_grid, moic_grid = [], []
    for em in entry:
        cells = [grid_cell(base, a, t, em, xm) for xm in exits]
        irr_grid.append([c[0] for c in cells])
        moic_grid.append([c[1] for c in cells])
    lev_grid = []
    for m, lev_run in leverage.items():
        row = []
        for xm in exits:
            exit_equity = xm * lev_run.rows["pf_ebitda"][YEARS] - lev_run.rows["net_debt"][YEARS]
            _, sponsor = sponsor_proceeds(exit_equity, lev_run.tx.equity, a.mip_pct)
            row.append(irr_from(sponsor, lev_run.tx.equity))
        lev_grid.append(row)
    afford = {irr: price_for_irr(base, a, t, irr) for irr in a.irr_band}
    return Results(base, downside, refi, cov, leverage, entry, exits, prices, irr_grid, moic_grid, lev_grid, afford)


def breach_point(t: Target, a: Assumptions, covenant: list[float], max_scale: float = 5.0,
                 tol: float = 1e-4) -> dict | None:
    """Distance to a covenant breach: the smallest k for which the downside's shortfall against the base case
    (revenue growth and margin, year by year) scaled by k breaches the covenant in some year. k = 1 is the
    downside itself; k = 2 is a downside twice as deep. Python analysis on top of the cross-checked model:
    it re-runs the same run() with a scaled case. None if no breach up to max_scale."""
    base, down = a.cases["base"], a.cases["downside"]

    def stressed(k: float) -> Run:
        g = tuple(b + k * (d - b) for b, d in zip(base.growth, down.growth))
        m = tuple(b + k * (d - b) for b, d in zip(base.margin_change, down.margin_change))
        a2 = replace(a, cases={**a.cases, "_stress": Case("_stress", f"Downside x{k:.2f}", g, m, False)})
        return run(t, a2, "_stress", covenant)

    if not stressed(max_scale).breach_years:
        return None
    lo, hi = 0.0, max_scale
    if stressed(lo).breach_years:
        hi = lo
    while hi - lo > tol:
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if stressed(mid).breach_years else (mid, hi)
    r = stressed(hi)
    y = r.breach_years[0]
    return {"scale": hi, "breach_year": y, "net_leverage": r.rows["net_leverage"][y], "covenant": r.rows["cov_max"][y],
            "pf_ebitda": r.rows["pf_ebitda"][y], "pf_margin": r.rows["pf_ebitda"][y] / r.rows["revenue"][y],
            "irr": r.irr,
            "growth": [b + hi * (d - b) for b, d in zip(base.growth, down.growth)],
            "margin_change": [b + hi * (d - b) for b, d in zip(base.margin_change, down.margin_change)]}
