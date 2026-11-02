"""Cross-check: the recalculated workbook against the Python replica.

Every marked cell (case rows and scalars, sensitivity grids, comps and
precedent statistics, the football field, merger consequences) is compared
with the value the Python code computes from the same inputs. The tolerance
is relative (1e-7 by default) with an absolute floor for values near zero;
IRRs are also reported to 4 decimal places, the standard set for the
cross-check.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

from techdeal.lbo.model import Results

SCALARS = {"offer": "offer_price", "eq_purchase": "equity_purchase", "ev": "ev", "pf_ltm": "pf_ebitda_ltm",
           "entry_pf": "entry_pf_multiple", "src_tlb": "tlb", "src_notes": "notes", "src_equity": "equity",
           "use_total": "uses", "use_fin": "fin_fee", "use_adv": "adv_fee"}
RUN_SCALARS = ("exit_ev", "exit_equity", "mip", "sponsor_exit", "moic", "irr")
ROWS = ("revenue", "adj_ebitda", "pf_ebitda", "net_interest", "amend_fee", "tax", "net_income", "fcf", "mandatory",
        "sweep", "draw", "repay", "cash", "rev_bal", "tlb_bal", "notes_bal", "net_debt", "net_leverage", "equity_bv",
        "total_assets", "bs_check")
COV_ROWS = ("cov_max", "headroom", "breach")


@dataclass
class Report:
    compared: int
    mismatches: list[tuple[str, float, float]]
    checks_total: float | None
    irr_4dp: dict[str, tuple[str, str]]

    @property
    def ok(self) -> bool:
        return not self.mismatches and self.checks_total == 0

    def summary(self) -> str:
        lines = [f"cells compared: {self.compared}", f"mismatches: {len(self.mismatches)}",
                 f"workbook checks total: {self.checks_total}"]
        for case, (x, p) in self.irr_4dp.items():
            lines.append(f"IRR {case}: workbook {x} vs Python {p}")
        for key, x, p in self.mismatches[:20]:
            lines.append(f"  {key}: workbook {x!r} vs Python {p!r}")
        return "\n".join(lines)


def expected_values(res: Results, comps_stats, comps_reg: dict, reg_implied, prec_stats, football: list[dict],
                    merger: dict, merger_grid: list[list[float]]) -> dict[str, float]:
    exp: dict[str, float] = {}
    runs = dict(res.cases)
    for i, run in enumerate(res.leverage.values()):
        runs[f"lev{i}"] = run
    for key, run in runs.items():
        for cell_key, attr in SCALARS.items():
            exp[f"{key}.{cell_key}"] = getattr(run.tx, attr)
        for attr in RUN_SCALARS:
            exp[f"{key}.{attr}"] = getattr(run, attr)
        for row in ROWS:
            for y, v in enumerate(run.rows[row]):
                if v is not None:
                    exp[f"{key}.row.{row}.{y}"] = v
        for row in COV_ROWS:
            for y, v in enumerate(run.rows[row]):
                if v is not None and y > 0:
                    exp[f"{key}.row.{row}.{y}"] = v
    for j, row in enumerate(res.irr_grid):
        for i, v in enumerate(row):
            if v is not None:
                exp[f"sens.irr.{j}.{i}"] = v
                exp[f"sens.moic.{j}.{i}"] = res.moic_grid[j][i]
        exp[f"sens.price.{j}"] = res.entry_prices[j]
    for j, row in enumerate(res.lev_irr_grid):
        for i, v in enumerate(row):
            exp[f"lev.irr.{j}.{i}"] = v
    lo, hi = sorted(res.affordability)
    exp["afford.IRR_Low"], exp["afford.IRR_High"] = res.affordability[lo], res.affordability[hi]
    for metric in ("ev_revenue", "ev_adj_ebitda"):
        for stat in ("p25", "median", "p75"):
            v = comps_stats.loc[metric, stat]
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                exp[f"comps.{metric}.{stat}"] = float(v)
    for k in ("slope", "intercept", "r2"):
        if comps_reg.get(k) is not None:
            exp[f"comps.reg.{k}"] = comps_reg[k]
    if reg_implied is not None:
        exp["comps.reg.implied"] = reg_implied
    for metric in ("ev_revenue", "ev_adj_ebitda", "premium_pct"):
        for stat in ("p25", "median", "p75"):
            v = prec_stats.loc[metric, stat]
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                exp[f"prec.{metric}.{stat}"] = float(v)
    for i, row in enumerate(football):
        if row["low"] is not None:
            exp[f"football.{i}.low"], exp[f"football.{i}.high"] = row["low"], row["high"]
    for k, v in merger.items():
        if k not in ("value", "stock", "cash"):
            exp[f"merger.{k}"] = v
    for j, row in enumerate(merger_grid):
        for i, v in enumerate(row):
            exp[f"merger.grid.{j}.{i}"] = v
    return exp


def compare(path: Path, cellmap: dict[str, tuple[str, str]], expected: dict[str, float],
            rel_tol: float = 1e-7, abs_tol: float = 1e-6) -> Report:
    wb = load_workbook(path, data_only=True, read_only=True)
    cache: dict[str, dict] = {}

    def value(sheet: str, cell: str):
        if sheet not in cache:
            cache[sheet] = {}
            for row in wb[sheet].iter_rows():
                for c in row:
                    if c.value is not None and hasattr(c, "coordinate"):
                        cache[sheet][c.coordinate] = c.value
        return cache[sheet].get(cell)

    mismatches, n = [], 0
    for key, exp in expected.items():
        if key not in cellmap:
            mismatches.append((f"{key} (no workbook cell)", None, exp))
            continue
        got = value(*cellmap[key])
        n += 1
        if not isinstance(got, (int, float)) or not math.isclose(float(got), float(exp), rel_tol=rel_tol,
                                                                 abs_tol=abs_tol):
            mismatches.append((key, got, exp))
    checks = value(*cellmap["checks.total"]) if "checks.total" in cellmap else None
    irr = {}
    for case in ("base", "downside", "refi"):
        got = value(*cellmap[f"{case}.irr"])
        exp = expected.get(f"{case}.irr")
        irr[case] = (f"{got:.4f}" if isinstance(got, (int, float)) else str(got), f"{exp:.4f}")
        if irr[case][0] != irr[case][1]:
            mismatches.append((f"{case}.irr (4 dp)", got, exp))
    wb.close()
    return Report(n, mismatches, checks, irr)
