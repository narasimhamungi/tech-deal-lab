"""Model inputs: the target's LTM figures from the snapshot plus the
assumptions in config/lbo.yml. The workbook writes these into input cells
and the Python replica computes from the same object, so the two can only
differ in their arithmetic, which is what the cross-check tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from techdeal.settings import CONFIG_DIR

YEARS = 5


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Target:
    ticker: str
    name: str
    ltm_end: str
    price: float                # unaffected share price (last close in the snapshot)
    price_as_of: str
    high_52w: float
    low_52w: float
    shares: float               # diluted, millions
    revenue: float
    prior_revenue: float | None
    operating_income: float
    d_and_a: float
    sbc: float
    cfo: float | None
    capex: float                # incl. capitalised software
    cash: float                 # cash and short-term investments
    debt: float
    book_equity: float
    net_income: float | None
    income_tax: float | None
    provenance: dict = field(default_factory=dict, compare=False)

    @property
    def adj_ebitda(self) -> float:
        return self.operating_income + self.d_and_a + self.sbc

    @classmethod
    def from_record(cls, rec: dict, price: dict) -> "Target":
        ltm, bal = rec["ltm"], rec["balance"]
        missing = [k for k in ("revenue", "operating_income", "d_and_a") if ltm.get(k) is None]
        if bal.get("equity") is None:
            missing.append("book equity")
        if missing:
            raise InputError(f"{rec['ticker']}: LBO needs LTM {missing}")
        return cls(
            ticker=rec["ticker"], name=rec["name"], ltm_end=rec["ltm_end"],
            price=float(price["last_close"]), price_as_of=str(price["as_of"]),
            high_52w=float(price["high_52w"]), low_52w=float(price["low_52w"]),
            shares=float(rec["shares"]["diluted"]), revenue=float(ltm["revenue"]),
            prior_revenue=rec.get("ltm_prior_revenue"), operating_income=float(ltm["operating_income"]),
            d_and_a=float(ltm["d_and_a"]), sbc=float(ltm.get("sbc") or 0.0), cfo=ltm.get("cfo"),
            capex=float((ltm.get("capex") or 0.0) + (ltm.get("capitalized_software") or 0.0)),
            cash=float((bal.get("cash") or 0.0) + (bal.get("st_investments") or 0.0)),
            debt=float(bal.get("debt") or 0.0), book_equity=float(bal["equity"]),
            net_income=ltm.get("net_income"), income_tax=ltm.get("income_tax"),
            provenance=rec.get("provenance", {}),
        )


@dataclass(frozen=True)
class Case:
    key: str
    label: str
    growth: tuple[float, ...]
    margin_change: tuple[float, ...]
    refinancing: bool


@dataclass(frozen=True)
class Assumptions:
    premium: float
    adv_fee_pct: float
    fin_fee_pct: float
    fee_amort_years: int
    min_cash: float
    cash_yield: float
    tax_rate: float
    exit_multiple: float | None      # None = exit at the entry PF multiple
    mip_pct: float
    base_rate: tuple[float, ...]
    rev_commitment: float
    rev_spread: float
    rev_fee: float
    tlb_multiple: float
    tlb_spread: float
    tlb_amort_pct: float
    sweep_pct: float
    notes_multiple: float
    notes_coupon: float
    cov_cushion: float
    cov_step_down: float
    refi_year: int
    refi_step_up: float
    refi_fee_pct: float
    refi_cov_reset: float
    cc_pct: float
    da_pct: float
    capex_pct: float
    nwc_pct: float
    cases: dict[str, Case]
    multiple_steps: tuple[float, ...]
    tlb_steps: tuple[float, ...]
    irr_band: tuple[float, float]

    @classmethod
    def from_config(cls, cfg: dict) -> "Assumptions":
        t, f, op, s = cfg["transaction"], cfg["financing"], cfg["operating"], cfg["sensitivity"]
        if int(t.get("holding_period_years", YEARS)) != YEARS:
            raise InputError(f"the workbook layout is built for a {YEARS}-year hold")
        exit_m = t.get("exit_multiple", "entry")
        cases = {}
        for key, c in cfg["cases"].items():
            src = cfg["cases"][c["operations_from"]] if c.get("operations_from") else c
            growth, margin = tuple(src["revenue_growth"]), tuple(src["margin_change_vs_ltm"])
            if len(growth) != YEARS or len(margin) != YEARS:
                raise InputError(f"case {key}: need {YEARS} years of growth and margin change")
            cases[key] = Case(key, c["label"], growth, margin, bool(c.get("refinancing", False)))
        if not {"base", "downside", "refi"} <= set(cases):
            raise InputError("cases must include base, downside and refi")
        base_rate = f["base_rate"] if isinstance(f["base_rate"], list) else [f["base_rate"]] * YEARS
        if len(base_rate) != YEARS:
            raise InputError(f"base_rate needs {YEARS} values")
        refi = cfg["refinancing"]
        if not 1 <= int(refi["refi_year"]) <= YEARS:
            raise InputError("refi_year must fall inside the holding period")
        return cls(
            premium=t["offer_premium"], adv_fee_pct=t["advisory_fees_pct_ev"],
            fin_fee_pct=t["financing_fees_pct_debt"], fee_amort_years=int(t["financing_fee_amortisation_years"]),
            min_cash=t["minimum_cash"], cash_yield=t["cash_yield"], tax_rate=t["tax_rate"],
            exit_multiple=None if exit_m in (None, "entry") else float(exit_m),
            mip_pct=t["management_incentive_pct"], base_rate=tuple(base_rate),
            rev_commitment=f["revolver"]["commitment"], rev_spread=f["revolver"]["spread"],
            rev_fee=f["revolver"]["commitment_fee"],
            tlb_multiple=f["term_loan_b"]["multiple_of_pf_ebitda"], tlb_spread=f["term_loan_b"]["spread"],
            tlb_amort_pct=f["term_loan_b"]["amortization_pct"], sweep_pct=f["term_loan_b"]["cash_sweep_pct"],
            notes_multiple=f["senior_notes"]["multiple_of_pf_ebitda"], notes_coupon=f["senior_notes"]["coupon"],
            cov_cushion=cfg["covenant"]["ebitda_cushion"], cov_step_down=cfg["covenant"]["annual_step_down"],
            refi_year=int(refi["refi_year"]),
            refi_step_up=refi["spread_step_up"], refi_fee_pct=refi["fee_pct"], refi_cov_reset=refi["covenant_reset"],
            cc_pct=op["cash_comp_pct_revenue"], da_pct=op["d_and_a_pct_revenue"], capex_pct=op["capex_pct_revenue"],
            nwc_pct=op["nwc_pct_of_revenue_change"], cases=cases,
            multiple_steps=tuple(s["multiple_steps"]), tlb_steps=tuple(s["tlb_multiple_steps"]),
            irr_band=tuple(s["lbo_irr_band"]),
        )


@dataclass(frozen=True)
class MergerAssumptions:
    stock_pct: float
    debt_rate: float
    synergies: float
    intangibles_pct: float
    intangibles_life: float
    tax_rate: float
    grid_stock_pct: tuple[float, ...]
    grid_synergies: tuple[float, ...]

    @classmethod
    def from_config(cls, cfg: dict) -> "MergerAssumptions":
        return cls(cfg["stock_consideration_pct"], cfg["new_debt_rate"], cfg["synergies_run_rate"],
                   cfg["intangibles_pct_of_price"], cfg["intangibles_life_years"], cfg["tax_rate"],
                   tuple(cfg["sensitivity"]["stock_pct"]), tuple(cfg["sensitivity"]["synergies"]))


def load_yaml(name: str, config_dir: Path = CONFIG_DIR) -> dict:
    return yaml.safe_load((Path(config_dir) / name).read_text(encoding="utf-8"))


def load_assumptions(config_dir: Path = CONFIG_DIR) -> tuple[Assumptions, MergerAssumptions]:
    return (Assumptions.from_config(load_yaml("lbo.yml", config_dir)),
            MergerAssumptions.from_config(load_yaml("merger.yml", config_dir)))
