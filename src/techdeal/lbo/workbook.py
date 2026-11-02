"""Formula-driven Excel workbook: inputs, target data, trading comps,
precedents, three LBO cases, a leverage sensitivity, entry/exit sensitivities,
the football field, merger consequences and a checks sheet.

Every number that is not a sourced input is a live formula. Inputs are blue,
formulas black, links to other sheets green; scalar assumptions are named
ranges (Premium, Tax_Rate, ...), so formulas read as the model reads.

One model template is written several times (Base, Downside, Refi and five
leverage variants) by the same function, so the cases cannot drift apart.
build() returns a map from verification keys to cells; verify.py compares
those cells, after recalculation, with the Python replica.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.defined_name import DefinedName

from techdeal.lbo.inputs import YEARS, Assumptions, MergerAssumptions, Target
from techdeal.merger import Acquirer

YC = ["C", "D", "E", "F", "G", "H"]          # close + years 1..5
FONT = "Arial"
BLUE, GREEN, BLACK, WHITE, RED, NAVY, GREY = "0000FF", "008000", "000000", "FFFFFF", "C00000", "1F3864", "F2F2F2"
FMT = {
    "m": '#,##0;(#,##0);"-"', "m1": '#,##0.0;(#,##0.0);"-"', "px": '$#,##0.00;($#,##0.00);"-"',
    "pct": '0.0%;(0.0%);"-"', "pct2": '0.00%;(0.00%);"-"', "x": '0.0"x";(0.0"x");"-"',
    "x2": '0.00"x";(0.00"x");"-"', "int": "0", "n2": "#,##0.00", "n4": "0.0000", "txt": "@",
}
THIN = Side(style="thin", color="808080")


def q(sheet: str, cell: str) -> str:
    """Absolute, quoted cross-sheet reference."""
    col = "".join(ch for ch in cell if ch.isalpha())
    row = "".join(ch for ch in cell if ch.isdigit())
    return f"'{sheet}'!${col}${row}"


class Writer:
    def __init__(self, wb: Workbook, title: str, widths: dict[str, float] | None = None):
        self.ws = wb.create_sheet(title)
        self.name = title
        for col, w in (widths or {"A": 46, "B": 14, **{c: 13 for c in YC}}).items():
            self.ws.column_dimensions[col].width = w
        self.ws.sheet_view.showGridLines = False
        self.ws.page_setup.orientation = "landscape"
        self.ws.sheet_properties.pageSetUpPr.fitToPage = True
        self.ws.page_setup.fitToHeight = 0

    def put(self, cell: str, value, style: str = "calc", fmt: str | None = None, bold: bool = False,
            italic: bool = False, align: str | None = None):
        c = self.ws[cell]
        c.value = value
        color = {"input": BLUE, "link": GREEN, "calc": BLACK, "label": BLACK, "note": "595959", "warn": RED}[style]
        c.font = Font(name=FONT, size=10, color=color, bold=bold, italic=italic or style == "note")
        if fmt:
            c.number_format = FMT.get(fmt, fmt)
        if style == "input":
            c.fill = PatternFill("solid", fgColor="FFF2CC")
        if align:
            c.alignment = Alignment(horizontal=align)
        return c

    def title(self, text: str, sub: str | None = None, width_cols: int = 8):
        for i in range(width_cols):
            cell = self.ws.cell(row=1, column=i + 1)
            cell.fill = PatternFill("solid", fgColor=NAVY)
        self.ws["A1"].value = text
        self.ws["A1"].font = Font(name=FONT, size=13, bold=True, color=WHITE)
        if sub:
            self.put("A2", sub, "note")

    def section(self, row: int, text: str, width_cols: int = 8):
        for i in range(width_cols):
            cell = self.ws.cell(row=row, column=i + 1)
            cell.fill = PatternFill("solid", fgColor=GREY)
            cell.border = Border(bottom=THIN)
        self.ws.cell(row=row, column=1).value = text
        self.ws.cell(row=row, column=1).font = Font(name=FONT, size=10, bold=True)

    def ref(self, cell: str) -> str:
        return q(self.name, cell)


@dataclass
class Block:
    sheet: str
    rows: dict[str, int] = field(default_factory=dict)
    scalars: dict[str, str] = field(default_factory=dict)   # key -> cell on this sheet

    def cell(self, key: str, year: int) -> str:
        return f"{YC[year]}{self.rows[key]}"

    def ref(self, key: str, year: int | None = None) -> str:
        return q(self.sheet, self.scalars[key] if year is None else self.cell(key, year))


@dataclass
class BuildResult:
    path: Path
    cellmap: dict[str, tuple[str, str]]
    blocks: dict[str, Block]


# ----------------------------------------------------------------------------- inputs

INPUT_NAMES: list[tuple[str, str, str, str, str]] = [
    # (section, name, label, unit/fmt, attribute)
    ("Transaction", "Premium", "Offer premium to the unaffected price", "pct", "premium"),
    ("Transaction", "Adv_Fee_Pct", "Advisory and deal fees (% of EV, expensed)", "pct2", "adv_fee_pct"),
    ("Transaction", "Fin_Fee_Pct", "Financing fees (% of funded debt, capitalised)", "pct2", "fin_fee_pct"),
    ("Transaction", "Fee_Amort_Years", "Financing fee amortisation (years)", "int", "fee_amort_years"),
    ("Transaction", "Min_Cash", "Minimum cash ($m)", "m", "min_cash"),
    ("Transaction", "Cash_Yield", "Interest on cash", "pct2", "cash_yield"),
    ("Transaction", "Tax_Rate", "Tax rate", "pct", "tax_rate"),
    ("Transaction", "Exit_Multiple_Override", "Exit multiple (blank = entry PF multiple)", "x", "exit_multiple"),
    ("Transaction", "MIP_Pct", "Management incentive (% of equity gain at exit)", "pct", "mip_pct"),
    ("Financing", "Rev_Commitment", "Revolver commitment ($m, undrawn at close)", "m", "rev_commitment"),
    ("Financing", "Rev_Spread", "Revolver spread over base rate", "pct2", "rev_spread"),
    ("Financing", "Rev_Fee", "Revolver commitment fee (undrawn)", "pct2", "rev_fee"),
    ("Financing", "TLB_Multiple", "Term loan B (x LTM PF EBITDA)", "x2", "tlb_multiple"),
    ("Financing", "TLB_Spread", "Term loan B spread over base rate", "pct2", "tlb_spread"),
    ("Financing", "TLB_Amort", "Term loan B amortisation (% of original, a year)", "pct2", "tlb_amort_pct"),
    ("Financing", "Sweep_Pct", "Cash sweep (% of cash above minimum)", "pct", "sweep_pct"),
    ("Financing", "Notes_Multiple", "Senior notes (x LTM PF EBITDA)", "x2", "notes_multiple"),
    ("Financing", "Notes_Coupon", "Senior notes coupon (fixed)", "pct2", "notes_coupon"),
    ("Covenant and refinancing", "Cov_Cushion", "Covenant: EBITDA cushion to closing leverage", "pct", "cov_cushion"),
    ("Covenant and refinancing", "Cov_Step_Down", "Covenant: annual step-down (x)", "x2", "cov_step_down"),
    ("Covenant and refinancing", "Refi_Year", "Refi case: amendment at the start of year", "int", "refi_year"),
    ("Covenant and refinancing", "Refi_Step_Up", "Refi case: term loan spread step-up", "pct2", "refi_step_up"),
    ("Covenant and refinancing", "Refi_Fee_Pct", "Refi case: amendment fee (% of term loan)", "pct2", "refi_fee_pct"),
    ("Covenant and refinancing", "Refi_Cov_Reset", "Refi case: covenant reset (x added)", "x2", "refi_cov_reset"),
    ("Operating (all cases)", "CC_Pct", "Cash compensation replacing stock comp (% of revenue)", "pct", "cc_pct"),
    ("Operating (all cases)", "DA_Pct", "D&A (% of revenue)", "pct", "da_pct"),
    ("Operating (all cases)", "Capex_Pct", "Capex incl. capitalised software (% of revenue)", "pct", "capex_pct"),
    ("Operating (all cases)", "NWC_Pct", "Increase in NWC (% of revenue change)", "pct", "nwc_pct"),
]


class Builder:
    def __init__(self, target: Target, a: Assumptions, ma: MergerAssumptions, comps: pd.DataFrame,
                 prec: pd.DataFrame, acquirer: Acquirer, meta: dict):
        self.t, self.a, self.ma, self.comps, self.prec, self.acq, self.meta = target, a, ma, comps, prec, acquirer, meta
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.cellmap: dict[str, tuple[str, str]] = {}
        self.blocks: dict[str, Block] = {}
        self.inp: dict[str, str] = {}      # name -> cell on Inputs
        self.case_rows: dict[str, dict[str, int]] = {}
        self.tgt: dict[str, str] = {}      # key -> quoted ref on Target

    def mark(self, key: str, sheet: str, cell: str):
        self.cellmap[key] = (sheet, cell)

    def name(self, name: str, sheet: str, cell: str):
        col = "".join(ch for ch in cell if ch.isalpha())
        row = "".join(ch for ch in cell if ch.isdigit())
        self.wb.defined_names[name] = DefinedName(name, attr_text=f"'{sheet}'!${col}${row}")

    # ------------------------------------------------------------------ Cover
    def cover(self):
        w = Writer(self.wb, "Cover", {"A": 30, "B": 95})
        w.title(f"Tech Deal Lab: {self.t.name} ({self.t.ticker})", None, 2)
        rows = [
            ("Purpose", "Take-private LBO with downside, covenant and refinancing cases; trading comps and "
                        "precedent transactions; merger consequences for a strategic buyer."),
            ("Data", f"SEC EDGAR XBRL company facts (LTM to {self.t.ltm_end}); share prices as of "
                     f"{self.t.price_as_of}. Precedent terms from the announcements linked in the Precedents sheet. "
                     "No Capital IQ, FactSet or Mergermarket data."),
            ("Units", "$ millions unless stated; per-share figures in $; shares in millions."),
            ("Timeline", "Close = LTM balance sheet date; years 1-5 are the holding period."),
            ("Colours", "Blue = input; black = formula; green = link to another sheet; shaded cells are inputs."),
            ("Circularity", "None. Interest is charged on opening balances."),
            ("Integrity", "The Checks sheet totals every structural check; it should read 0 errors."),
        ]
        r = 3
        if self.meta.get("synthetic"):
            w.put("A3", "SYNTHETIC", "warn", bold=True)
            w.put("B3", self.meta.get("note", ""), "warn", bold=True)
            r = 4
        for label, text in rows:
            w.put(f"A{r}", label, "label", bold=True)
            w.put(f"B{r}", text, "label")
            w.ws[f"B{r}"].alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        r += 1
        w.put(f"A{r}", "Sheets", "label", bold=True)
        r += 1
        for name, text in [
            ("Inputs", "Every assumption (named ranges) and the operating cases."),
            ("Target", "Target LTM financials with the XBRL fact behind each number; fiscal-year history."),
            ("Comps", "Trading comparables: EV, multiples, Rule of 40, growth regression, quartiles."),
            ("Precedents", "Announced software deals, multiples from the target's filings before announcement."),
            ("S&U", "Sources and uses, entry multiples and the capital structure at close."),
            ("Base / Downside / Refi", "Operating model, debt schedule, credit statistics, balance sheet, returns."),
            ("Sensitivity", "IRR and MOIC by entry and exit multiple; IRR by leverage; LBO affordability."),
            ("Leverage", "Five copies of the base model at different term loan sizes (feeds Sensitivity)."),
            ("Football", "Valuation ranges per share by method."),
            ("Merger", "Accretion / dilution for the strategic acquirer, synergy breakeven, sensitivity."),
            ("Summary", "Cases side by side."),
            ("Checks", "Structural checks and business flags."),
        ]:
            w.put(f"A{r}", name, "label")
            w.put(f"B{r}", text, "label")
            r += 1

    # ------------------------------------------------------------------ Inputs
    def inputs(self):
        w = Writer(self.wb, "Inputs")
        w.title("Inputs", "Blue shaded cells are assumptions. Scalars are named ranges used by every formula.")
        r, section = 4, None
        for sec, nm, label, fmt, attr in INPUT_NAMES:
            if sec != section:
                w.section(r, sec)
                r += 1
                section = sec
            value = getattr(self.a, attr)
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", value, "input", fmt)
            self.inp[nm] = f"C{r}"
            self.name(nm, "Inputs", f"C{r}")
            r += 1
        w.put(f"A{r}", "Holding period (years; fixed by the layout)", "label")
        w.put(f"C{r}", YEARS, "calc", "int")
        self.name("Hold_Years", "Inputs", f"C{r}")
        r += 2
        w.section(r, "By year")
        for i, c in enumerate(YC[1:], start=1):
            w.put(f"{c}{r}", f"Year {i}", "label", bold=True, align="right")
        r += 1
        w.put(f"A{r}", "Base rate (SOFR assumption)", "label")
        for i, c in enumerate(YC[1:]):
            w.put(f"{c}{r}", self.a.base_rate[i], "input", "pct2")
        self.base_rate_row = r
        r += 2
        downside_rows = None
        for key in ("base", "downside", "refi"):
            case = self.a.cases[key]
            w.section(r, f"Case: {case.label}")
            r += 1
            rows = {}
            for label, attr, rk in (("Revenue growth", "growth", "growth"),
                                    ("Adj. EBITDA margin change vs LTM", "margin_change", "margin")):
                w.put(f"A{r}", label, "label")
                for i, c in enumerate(YC[1:]):
                    if key == "refi" and downside_rows:
                        w.put(f"{c}{r}", f"={c}{downside_rows[rk]}", "calc", "pct")
                    else:
                        w.put(f"{c}{r}", getattr(case, attr)[i], "input", "pct")
                rows[rk] = r
                r += 1
            w.put(f"A{r}", "Amendment and refinancing apply (1 = yes)", "label")
            w.put(f"C{r}", 1 if case.refinancing else 0, "input", "int")
            rows["refi_flag"] = r
            r += 1
            if key == "refi":
                w.put(f"A{r}", "Operations follow the downside case (linked).", "note")
                r += 1
            if key == "downside":
                downside_rows = rows
            self.case_rows[key] = rows
            r += 1
        w.section(r, "Sensitivity grids")
        r += 1
        w.put(f"A{r}", "Entry / exit multiple steps (x)", "label")
        for i, c in enumerate(YC[1:]):
            w.put(f"{c}{r}", self.a.multiple_steps[i], "input", "x")
        self.mult_steps_row = r
        r += 1
        w.put(f"A{r}", "Term loan multiple steps (x)", "label")
        for i, c in enumerate(YC[1:]):
            w.put(f"{c}{r}", self.a.tlb_steps[i], "input", "x2")
        self.tlb_steps_row = r
        r += 1
        for nm, label, val in (("IRR_Low", "LBO affordability: IRR (low end)", self.a.irr_band[0]),
                               ("IRR_High", "LBO affordability: IRR (high end)", self.a.irr_band[1])):
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", val, "input", "pct")
            self.name(nm, "Inputs", f"C{r}")
            r += 1
        r += 1
        w.section(r, "Merger consequences")
        r += 1
        for nm, label, val, fmt in (
                ("Merger_Stock_Pct", "Stock consideration (% of equity value)", self.ma.stock_pct, "pct"),
                ("Merger_Debt_Rate", "Interest rate on new acquisition debt", self.ma.debt_rate, "pct2"),
                ("Merger_Synergies", "Run-rate pre-tax synergies ($m)", self.ma.synergies, "m"),
                ("Merger_Intang_Pct", "Amortisable intangibles (% of equity value)", self.ma.intangibles_pct, "pct"),
                ("Merger_Intang_Life", "Intangibles life (years)", self.ma.intangibles_life, "int"),
                ("Merger_Tax", "Normalised tax rate (both companies)", self.ma.tax_rate, "pct")):
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", val, "input", fmt)
            self.name(nm, "Inputs", f"C{r}")
            r += 1
        w.put(f"A{r}", "Sensitivity: stock consideration", "label")
        for i, c in enumerate(YC[1:]):
            w.put(f"{c}{r}", self.ma.grid_stock_pct[i], "input", "pct")
        self.merger_stock_row = r
        r += 1
        w.put(f"A{r}", "Sensitivity: synergies ($m)", "label")
        for i, c in enumerate(YC[1:]):
            w.put(f"{c}{r}", self.ma.grid_synergies[i], "input", "m")
        self.merger_syn_row = r
        if self.a.exit_multiple is None:
            w.ws[self.inp["Exit_Multiple_Override"]].value = None
        w.ws.freeze_panes = "C4"

    # ------------------------------------------------------------------ Target
    def target(self):
        t = self.t
        w = Writer(self.wb, "Target", {"A": 44, "B": 8, "C": 14, "D": 14, "E": 14, "F": 3, "G": 110})
        w.title(f"Target: {t.name} ({t.ticker})", f"LTM to {t.ltm_end}. Column G cites the XBRL fact(s) behind each "
                                                 "input (concept, form, filing date, accession).", 7)
        p = t.provenance
        items = [
            ("price", "Unaffected share price", "$", t.price, "px", f"Last close on {t.price_as_of}"),
            ("high", "52-week high", "$", t.high_52w, "px", "52 weeks to the price date"),
            ("low", "52-week low", "$", t.low_52w, "px", "52 weeks to the price date"),
            ("shares", "Diluted shares", "m", t.shares, "m1",
             "; ".join(str(p[k]) for k in ("shares.outstanding", "shares.weighted_diluted") if k in p)
             or "larger of cover-page and weighted diluted shares"),
            ("revenue", "LTM revenue", "$m", t.revenue, "m", p.get("revenue", "")),
            ("prior_revenue", "LTM revenue one year earlier", "$m", t.prior_revenue, "m", "same method, a year earlier"),
            ("oi", "LTM operating income", "$m", t.operating_income, "m", p.get("operating_income", "")),
            ("da", "LTM D&A", "$m", t.d_and_a, "m", p.get("d_and_a", "")),
            ("sbc", "LTM stock-based compensation", "$m", t.sbc, "m", p.get("sbc", "")),
            ("cfo", "LTM cash from operations", "$m", t.cfo, "m", p.get("cfo", "")),
            ("capex", "LTM capex incl. capitalised software", "$m", t.capex, "m",
             "; ".join(str(p[k]) for k in ("capex", "capitalized_software") if k in p)),
            ("cash", "Cash and short-term investments", "$m", t.cash, "m",
             "; ".join(str(p[k]) for k in ("balance.cash", "balance.st_investments") if k in p)),
            ("debt", "Debt (excl. operating leases)", "$m", t.debt, "m", str(p.get("balance.debt_basis", ""))),
            ("equity", "Book equity", "$m", t.book_equity, "m", str(p.get("balance.equity", ""))),
            ("ni", "LTM net income", "$m", t.net_income, "m", p.get("net_income", "")),
            ("tax", "LTM income tax expense", "$m", t.income_tax, "m", p.get("income_tax", "")),
        ]
        w.section(3, "Inputs from filings and prices", 7)
        r = 4
        for key, label, unit, val, fmt, src in items:
            w.put(f"A{r}", label, "label")
            w.put(f"B{r}", unit, "note")
            w.put(f"C{r}", val, "input", fmt)
            w.put(f"G{r}", src, "note")
            self.tgt[key] = w.ref(f"C{r}")
            r += 1
        r += 1
        w.section(r, "Derived", 7)
        r += 1
        T = self.tgt
        derived = [
            ("adj", "Adj. EBITDA (operating income + D&A + SBC)", f"={T['oi']}+{T['da']}+{T['sbc']}", "m"),
            ("adj_margin", "Adj. EBITDA margin", None, "pct"),
            ("growth", "Revenue growth (LTM vs prior LTM)", f"=IF({T['prior_revenue']}>0,{T['revenue']}/{T['prior_revenue']}-1,\"n.a.\")", "pct"),
            ("sbc_pct", "SBC % of revenue", f"={T['sbc']}/{T['revenue']}", "pct"),
            ("fcf", "Free cash flow (CFO - capex)", f"={T['cfo']}-{T['capex']}", "m"),
            ("fcf_margin", "FCF margin", None, "pct"),
            ("mcap", "Market cap at the unaffected price", f"={T['price']}*{T['shares']}", "m"),
            ("ev", "Enterprise value at the unaffected price", None, "m"),
            ("ev_rev", "EV / LTM revenue", None, "x"),
            ("ev_adj", "EV / LTM adj. EBITDA", None, "x"),
            ("pretax", "LTM pre-tax income (net income + tax)", f"={T['ni']}+{T['tax']}", "m"),
        ]
        for key, label, formula, fmt in derived:
            T[key] = w.ref(f"C{r}")
            if key == "adj_margin":
                formula = f"={T['adj']}/{T['revenue']}"
            elif key == "fcf_margin":
                formula = f"={T['fcf']}/{T['revenue']}"
            elif key == "ev":
                formula = f"={T['mcap']}+{T['debt']}-{T['cash']}"
            elif key == "ev_rev":
                formula = f"={T['ev']}/{T['revenue']}"
            elif key == "ev_adj":
                formula = f"=IF({T['adj']}>0,{T['ev']}/{T['adj']},\"n.m.\")"
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", formula, "calc", fmt)
            r += 1
        self.mark("target.adj_ebitda", "Target", T["adj"].split("!")[1].replace("$", ""))
        self.mark("target.ev", "Target", T["ev"].split("!")[1].replace("$", ""))
        hist = self.meta.get("history") or {}
        if hist:
            r += 1
            w.section(r, "Fiscal-year history (10-K)", 7)
            r += 1
            years = sorted(hist)[-3:]
            cols = ["C", "D", "E"][-len(years):]
            for c, y in zip(cols, years):
                w.put(f"{c}{r}", f"FY {y}", "label", bold=True, align="right")
            r += 1
            for field_key, label in (("revenue", "Revenue"), ("gross_profit", "Gross profit"),
                                     ("operating_income", "Operating income"), ("sbc", "Stock-based compensation"),
                                     ("d_and_a", "D&A"), ("cfo", "Cash from operations"), ("net_income", "Net income")):
                w.put(f"A{r}", label, "label")
                for c, y in zip(cols, years):
                    w.put(f"{c}{r}", hist[y].get(field_key), "input", "m")
                r += 1

    # ------------------------------------------------------------------ Comps
    def comps_sheet(self):
        df = self.comps.copy()
        df["_eligible"] = df["revenue_growth"].notna() & df["ev_revenue"].notna()
        df = df.sort_values(["_eligible", "ev_revenue"], ascending=[False, False])
        cols = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T",
                "U", "V", "W", "X", "Y", "Z", "AA"]
        widths = {c: 11 for c in cols}
        widths.update({"A": 9, "B": 30, "C": 11})
        w = Writer(self.wb, "Comps", widths)
        w.title("Trading comparables", "Inputs (blue) from SEC XBRL company facts and share prices; everything to the "
                                       "right of LTM capex is a formula. n.m. = not meaningful (EBITDA <= 0).", 27)
        heads = ["Ticker", "Company", "LTM end", "Price ($)", "Diluted shares (m)", "Debt", "Cash & ST inv.",
                 "LTM revenue", "Prior LTM revenue", "LTM op. income", "LTM D&A", "LTM SBC", "LTM CFO",
                 "LTM capex", "Market cap", "EV", "Revenue growth", "Adj. EBITDA", "Adj. EBITDA margin", "FCF",
                 "FCF margin", "Rule of 40", "EV / revenue", "EV / adj. EBITDA", "Growth-adj. EV / revenue",
                 "SBC % revenue", "Growth (%)"]
        hr = 4
        for c, h in zip(cols, heads):
            w.put(f"{c}{hr}", h, "label", bold=True, align="center")
            w.ws[f"{c}{hr}"].alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
            w.ws[f"{c}{hr}"].border = Border(bottom=THIN)
        w.ws.row_dimensions[hr].height = 42
        first = hr + 1
        r = first
        n_elig = int(df["_eligible"].sum())
        for ticker, row in df.iterrows():
            capex = row.get("capex_total")
            vals = [ticker, row["name"], row["ltm_end"], row["price"], row["shares"], row["debt"],
                    row["cash_and_investments"], row["revenue"], row.get("prior_revenue"), row.get("operating_income"),
                    row.get("d_and_a"), row.get("sbc"), row.get("cfo"), capex]
            fmts = [None, None, None, "px", "m1", "m", "m", "m", "m", "m", "m", "m", "m", "m"]
            for c, v, f in zip(cols[:14], vals, fmts):
                w.put(f"{c}{r}", None if (isinstance(v, float) and pd.isna(v)) else v,
                      "input" if c not in ("A", "B", "C") else "label", f)
            fx = {
                "O": f"=D{r}*E{r}", "P": f"=O{r}+F{r}-G{r}",
                "Q": f"=IF(I{r}>0,H{r}/I{r}-1,\"n.a.\")",
                "R": f"=IF(AND(ISNUMBER(J{r}),ISNUMBER(K{r})),J{r}+K{r}+L{r},\"n.a.\")",
                "S": f"=IF(ISNUMBER(R{r}),R{r}/H{r},\"n.a.\")",
                "T": f"=IF(ISNUMBER(M{r}),M{r}-N{r},\"n.a.\")", "U": f"=IF(ISNUMBER(T{r}),T{r}/H{r},\"n.a.\")",
                "V": f"=IF(AND(ISNUMBER(Q{r}),ISNUMBER(U{r})),(Q{r}+U{r})*100,\"n.a.\")",
                "W": f"=P{r}/H{r}", "X": f"=IF(ISNUMBER(R{r}),IF(R{r}>0,P{r}/R{r},\"n.m.\"),\"n.a.\")",
                "Y": f"=IF(ISNUMBER(Q{r}),IF(Q{r}>0,W{r}/(Q{r}*100),\"n.m.\"),\"n.m.\")", "Z": f"=L{r}/H{r}",
                "AA": f"=IF(ISNUMBER(Q{r}),Q{r}*100,\"n.a.\")",
            }
            fmt = {"O": "m", "P": "m", "Q": "pct", "R": "m", "S": "pct", "T": "m", "U": "pct", "V": "m1", "W": "x",
                   "X": "x", "Y": "x2", "Z": "pct", "AA": "m1"}
            for c, f in fx.items():
                w.put(f"{c}{r}", f, "calc", fmt[c])
            r += 1
        last = r - 1
        self.comps_rows = (first, last)
        r += 1
        stat_cols = {"Q": "pct", "S": "pct", "U": "pct", "V": "m1", "W": "x", "X": "x", "Y": "x2", "Z": "pct"}
        self.comps_stats = {}
        for label, fn in (("25th percentile", "QUARTILE({rng},1)"), ("Median", "MEDIAN({rng})"),
                          ("75th percentile", "QUARTILE({rng},3)"), ("Mean", "AVERAGE({rng})"),
                          ("Count", "COUNT({rng})")):
            w.put(f"B{r}", label, "label", bold=True)
            for c, f in stat_cols.items():
                w.put(f"{c}{r}", "=" + fn.format(rng=f"{c}{first}:{c}{last}"), "calc", "int" if label == "Count" else f)
            self.comps_stats[label] = r
            r += 1
        for key, col in (("ev_revenue", "W"), ("ev_adj_ebitda", "X")):
            for stat, label in (("p25", "25th percentile"), ("median", "Median"), ("p75", "75th percentile")):
                self.mark(f"comps.{key}.{stat}", "Comps", f"{col}{self.comps_stats[label]}")
        r += 1
        w.section(r, "EV / revenue vs revenue growth (comps with both values)", 27)
        r += 1
        el_last = first + n_elig - 1
        reg = {}
        for key, label, f, fmt in (("slope", "Slope (x per growth point)", f"=SLOPE(W{first}:W{el_last},AA{first}:AA{el_last})", "n4"),
                                   ("intercept", "Intercept (x)", f"=INTERCEPT(W{first}:W{el_last},AA{first}:AA{el_last})", "n2"),
                                   ("r2", "R-squared", f"=RSQ(W{first}:W{el_last},AA{first}:AA{el_last})", "n2"),
                                   ("n", "Companies in the regression", f"=COUNT(W{first}:W{el_last})", "int")):
            w.put(f"B{r}", label, "label")
            w.put(f"D{r}", f, "calc", fmt)
            reg[key] = w.ref(f"D{r}")
            self.mark(f"comps.reg.{key}", "Comps", f"D{r}")
            r += 1
        T = self.tgt
        w.put(f"B{r}", "Target growth (%)", "label")
        w.put(f"D{r}", f"=IF(ISNUMBER({T['growth']}),{T['growth']}*100,\"n.a.\")", "link", "m1")
        tg = f"D{r}"
        r += 1
        w.put(f"B{r}", "Regression-implied EV / revenue for the target", "label")
        w.put(f"D{r}", f"=IF(ISNUMBER({tg}),{reg['intercept']}+{reg['slope']}*{tg},\"n.a.\")", "calc", "x")
        self.reg_implied = w.ref(f"D{r}")
        self.mark("comps.reg.implied", "Comps", f"D{r}")
        r += 2
        w.put(f"B{r}", "Target at the unaffected price", "label", bold=True)
        w.put(f"W{r}", f"={T['ev_rev']}", "link", "x")
        w.put(f"X{r}", f"={T['ev_adj']}", "link", "x")
        w.put(f"Q{r}", f"={T['growth']}", "link", "pct")
        w.put(f"S{r}", f"={T['adj_margin']}", "link", "pct")
        w.ws.freeze_panes = f"C{first}"

    def comps_ref(self, col: str, stat: str) -> str:
        return q("Comps", f"{col}{self.comps_stats[stat]}")

    # ------------------------------------------------------------------ Precedents
    def precedents_sheet(self):
        df = self.prec.copy().sort_values("announced")
        cols = [chr(ord("A") + i) for i in range(26)] + ["AA", "AB", "AC", "AD"]
        widths = {c: 11 for c in cols}
        widths.update({"A": 11, "C": 26, "E": 30, "R": 40, "AC": 11, "AD": 11})
        w = Writer(self.wb, "Precedents", widths)
        w.title("Precedent transactions", "Terms as announced (source in column R). Shares, debt, cash and LTM figures "
                                          "from the target's XBRL filings dated before the announcement. Deals whose "
                                          "implied value misses the headline by more than 10% are kept out of the "
                                          "statistics.", 30)
        heads = ["Deal", "Announced", "Acquirer", "Type", "Target", "Offer price ($)", "Diluted shares (m)", "Debt",
                 "Cash & ST inv.", "LTM revenue", "Prior LTM revenue", "LTM op. income", "LTM D&A", "LTM SBC",
                 "Headline value ($m)", "Headline basis", "Stated premium", "Source", "Implied equity",
                 "Implied EV", "EV / revenue", "Adj. EBITDA", "EV / adj. EBITDA", "Revenue growth",
                 "Gap to headline", "In statistics", "EV / revenue (stats)", "EV / adj. EBITDA (stats)", "LTM end",
                 "Filings up to"]
        hr = 4
        for c, h in zip(cols, heads):
            w.put(f"{c}{hr}", h, "label", bold=True)
            w.ws[f"{c}{hr}"].alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
            w.ws[f"{c}{hr}"].border = Border(bottom=THIN)
        w.ws.row_dimensions[hr].height = 42
        first = r = hr + 1
        tol = 0.10
        for did, row in df.iterrows():
            vals = [did, row["announced"], row["acquirer"], row["acquirer_type"], row["target"], row["offer_price"],
                    row["diluted_shares"], row["debt"], row["cash_and_investments"], row["ltm_revenue"],
                    row.get("prior_revenue"), row.get("ltm_operating_income"), row.get("ltm_d_and_a"),
                    row.get("ltm_sbc"), row.get("headline_value"), row["headline_basis"], row.get("premium_pct"),
                    row["source_url"]]
            fmts = [None, None, None, None, None, "px", "m1", "m", "m", "m", "m", "m", "m", "m", "m", None, "pct", None]
            for c, v, f in zip(cols[:18], vals, fmts):
                if isinstance(v, float) and pd.isna(v):
                    v = None
                w.put(f"{c}{r}", v, "label" if c in ("A", "B", "C", "D", "E", "P", "R") else "input", f)
            if row["source_url"]:
                w.ws[f"R{r}"].hyperlink = row["source_url"]
            fx = {
                "S": (f"=F{r}*G{r}", "m"), "T": (f"=S{r}+H{r}-I{r}", "m"), "U": (f"=T{r}/J{r}", "x"),
                "V": (f"=IF(AND(ISNUMBER(L{r}),ISNUMBER(M{r})),L{r}+M{r}+N{r},\"n.a.\")", "m"),
                "W": (f"=IF(ISNUMBER(V{r}),IF(V{r}>0,T{r}/V{r},\"n.m.\"),\"n.a.\")", "x"),
                "X": (f"=IF(K{r}>0,J{r}/K{r}-1,\"n.a.\")", "pct"),
                "Y": (f"=IF(O{r}>0,IF(P{r}=\"equity\",S{r}/O{r}-1,IF(P{r}=\"enterprise\",T{r}/O{r}-1,"
                      f"IF(ABS(S{r}/O{r}-1)<=ABS(T{r}/O{r}-1),S{r}/O{r}-1,T{r}/O{r}-1))),\"n.a.\")", "pct"),
                "Z": (f"=IF(ISNUMBER(Y{r}),IF(ABS(Y{r})<={tol},\"yes\",\"no\"),\"no\")", None),
                "AA": (f"=IF(Z{r}=\"yes\",U{r},\"excl.\")", "x"),
                "AB": (f"=IF(AND(Z{r}=\"yes\",ISNUMBER(W{r})),W{r},\"excl.\")", "x"),
            }
            for c, (f, fmt) in fx.items():
                w.put(f"{c}{r}", f, "calc", fmt, align="center" if c == "Z" else None)
            w.put(f"AC{r}", row["ltm_end"], "label")
            w.put(f"AD{r}", row.get("filed_by"), "label")
            r += 1
        last = r - 1
        r += 1
        self.prec_stats = {}
        for label, fn in (("25th percentile", "QUARTILE({rng},1)"), ("Median", "MEDIAN({rng})"),
                          ("75th percentile", "QUARTILE({rng},3)"), ("Mean", "AVERAGE({rng})"),
                          ("Count", "COUNT({rng})")):
            w.put(f"E{r}", label, "label", bold=True)
            for c, f in (("AA", "x"), ("AB", "x"), ("Q", "pct"), ("X", "pct")):
                w.put(f"{c}{r}", "=" + fn.format(rng=f"{c}{first}:{c}{last}"), "calc", "int" if label == "Count" else f)
            self.prec_stats[label] = r
            r += 1
        for key, col in (("ev_revenue", "AA"), ("ev_adj_ebitda", "AB"), ("premium_pct", "Q")):
            for stat, label in (("p25", "25th percentile"), ("median", "Median"), ("p75", "75th percentile")):
                self.mark(f"prec.{key}.{stat}", "Precedents", f"{col}{self.prec_stats[label]}")
        self.prec_rows = (first, last)
        r += 1
        w.put(f"E{r}", "Deals in the table", "label")
        w.put(f"F{r}", f"=COUNTA(A{first}:A{last})", "calc", "int")
        self.prec_count = w.ref(f"F{r}")
        r += 1
        w.put(f"E{r}", "Deals with an https source", "label")
        w.put(f"F{r}", f"=COUNTIF(R{first}:R{last},\"https://*\")", "calc", "int")
        self.prec_sourced = w.ref(f"F{r}")
        r += 1
        w.put(f"E{r}", "Deals kept out of the statistics", "label")
        w.put(f"F{r}", f"=COUNTIF(Z{first}:Z{last},\"no\")", "calc", "int")
        self.prec_excluded = w.ref(f"F{r}")
        w.ws.freeze_panes = f"F{first}"

    def prec_ref(self, col: str, stat: str) -> str:
        return q("Precedents", f"{col}{self.prec_stats[stat]}")

    # ------------------------------------------------------------------ model block
    def model_block(self, w: Writer, top: int, label: str, case_key: str, tlb_formula: str,
                    cov_from: Block | None) -> Block:
        """One full LBO instance starting at row `top` of sheet w."""
        T = self.tgt
        cr = self.case_rows[case_key]
        refi = q("Inputs", f"C{cr['refi_flag']}")
        b = Block(w.name)
        R = b.rows
        w.section(top, label)
        r = top + 1
        tx = [
            ("offer", "Offer price per share ($)", f"={T['price']}*(1+Premium)", "px", "calc"),
            ("shares", "Diluted shares (m)", f"={T['shares']}", "m1", "link"),
            ("eq_purchase", "Equity purchase price", None, "m", "calc"),
            ("debt0", "Plus: existing debt", f"={T['debt']}", "m", "link"),
            ("cash0", "Less: cash and short-term investments", f"={T['cash']}", "m", "link"),
            ("ev", "Enterprise value", None, "m", "calc"),
            ("rev_ltm", "LTM revenue", f"={T['revenue']}", "m", "link"),
            ("adj_ltm", "LTM adj. EBITDA", f"={T['adj']}", "m", "link"),
            ("cc_ltm", "Less: cash compensation replacing stock comp", None, "m", "calc"),
            ("pf_ltm", "LTM PF EBITDA", None, "m", "calc"),
            ("ev_rev", "EV / LTM revenue", None, "x", "calc"),
            ("ev_adj", "EV / LTM adj. EBITDA", None, "x", "calc"),
            ("entry_pf", "EV / LTM PF EBITDA (entry multiple)", None, "x", "calc"),
            ("tlb_mult", "Term loan B multiple (x PF EBITDA)", tlb_formula, "x2", "link"),
            ("notes_mult", "Senior notes multiple (x PF EBITDA)", "=Notes_Multiple", "x2", "link"),
            (None, "Sources", None, None, None),
            ("src_revolver", "Revolver drawn at close", 0, "m", "input"),
            ("src_tlb", "Term loan B", None, "m", "calc"),
            ("src_notes", "Senior notes", None, "m", "calc"),
            ("src_cash", "Existing cash used (above minimum cash)", None, "m", "calc"),
            ("src_equity", "Sponsor equity", None, "m", "calc"),
            ("src_total", "Total sources", None, "m", "calc"),
            (None, "Uses", None, None, None),
            ("use_equity", "Purchase of equity", None, "m", "calc"),
            ("use_refi", "Refinance existing debt", None, "m", "calc"),
            ("use_adv", "Advisory and deal fees", None, "m", "calc"),
            ("use_fin", "Financing fees", None, "m", "calc"),
            ("use_total", "Total uses", None, "m", "calc"),
            ("su_check", "Sources - uses", None, "m", "calc"),
            ("equity_pct", "Sponsor equity % of sources", None, "pct", "calc"),
            ("lev_close", "Total debt / LTM PF EBITDA at close", None, "x2", "calc"),
            ("exit_mult", "Exit multiple (EV / PF EBITDA)", None, "x", "calc"),
        ]
        for key, lab, _, _, _ in tx:
            if key is None:
                w.put(f"A{r}", lab, "label", bold=True)
            else:
                b.scalars[key] = f"C{r}"
                w.put(f"A{r}", lab, "label")
            r += 1
        S = {k: v for k, v in b.scalars.items()}
        formulas = {
            "eq_purchase": f"={S['offer']}*{S['shares']}",
            "ev": f"={S['eq_purchase']}+{S['debt0']}-{S['cash0']}",
            "cc_ltm": f"=CC_Pct*{S['rev_ltm']}", "pf_ltm": f"={S['adj_ltm']}-{S['cc_ltm']}",
            "ev_rev": f"={S['ev']}/{S['rev_ltm']}", "ev_adj": f"=IF({S['adj_ltm']}>0,{S['ev']}/{S['adj_ltm']},\"n.m.\")",
            "entry_pf": f"={S['ev']}/{S['pf_ltm']}",
            "src_tlb": f"={S['tlb_mult']}*{S['pf_ltm']}", "src_notes": f"={S['notes_mult']}*{S['pf_ltm']}",
            "src_cash": f"={S['cash0']}-Min_Cash",
            "src_equity": f"={S['use_total']}-({S['src_revolver']}+{S['src_tlb']}+{S['src_notes']}+{S['src_cash']})",
            "src_total": f"={S['src_revolver']}+{S['src_tlb']}+{S['src_notes']}+{S['src_cash']}+{S['src_equity']}",
            "use_equity": f"={S['eq_purchase']}", "use_refi": f"={S['debt0']}", "use_adv": f"=Adv_Fee_Pct*{S['ev']}",
            "use_fin": f"=Fin_Fee_Pct*({S['src_revolver']}+{S['src_tlb']}+{S['src_notes']})",
            "use_total": f"={S['use_equity']}+{S['use_refi']}+{S['use_adv']}+{S['use_fin']}",
            "su_check": f"={S['src_total']}-{S['use_total']}", "equity_pct": f"={S['src_equity']}/{S['src_total']}",
            "lev_close": f"=({S['src_revolver']}+{S['src_tlb']}+{S['src_notes']})/{S['pf_ltm']}",
            "exit_mult": f"=IF(ISNUMBER(Exit_Multiple_Override),Exit_Multiple_Override,{S['entry_pf']})",
        }
        for key, lab, f, fmt, style in tx:
            if key is None:
                continue
            w.put(S[key], formulas.get(key, f), style, fmt)
        r += 1
        # projection rows ------------------------------------------------
        spec: list[tuple] = [
            ("@", "Operating model"), ("year", "Year", "int"), ("growth", "Revenue growth", "pct"),
            ("revenue", "Revenue", "m"), ("adj_margin", "Adj. EBITDA margin", "pct"),
            ("adj_ebitda", "Adj. EBITDA", "m"), ("cash_comp", "Less: cash compensation replacing stock comp", "m"),
            ("pf_ebitda", "PF EBITDA", "m"), ("pf_margin", "PF EBITDA margin", "pct"), ("d_and_a", "D&A", "m"),
            ("ebit", "EBIT", "m"),
            ("@", "Interest and taxes"), ("base_rate", "Base rate", "pct2"), ("rate_revolver", "Revolver rate", "pct2"),
            ("rate_tlb", "Term loan B rate", "pct2"), ("int_revolver", "Revolver interest", "m1"),
            ("commitment_fee", "Revolver commitment fee", "m1"), ("int_tlb", "Term loan B interest", "m1"),
            ("int_notes", "Senior notes interest", "m1"), ("int_income", "Less: interest income on cash", "m1"),
            ("net_interest", "Net cash interest", "m1"), ("fee_amort", "Financing fee amortisation (non-cash)", "m1"),
            ("amend_fee", "Amendment fee", "m1"), ("ebt", "Pre-tax income", "m"), ("tax", "Tax", "m"),
            ("net_income", "Net income", "m"),
            ("@", "Cash flow"), ("d_nwc", "Increase / (decrease) in net working capital", "m"),
            ("cfo", "Cash from operations", "m"), ("capex", "Capex incl. capitalised software", "m"),
            ("fcf", "Free cash flow before debt repayment", "m"),
            ("@", "Debt schedule"), ("mandatory", "Term loan B mandatory amortisation", "m"),
            ("pre_cash", "Cash before revolver and sweep", "m"), ("draw", "Revolver draw", "m"),
            ("repay", "Revolver repayment", "m"), ("post_revolver", "Cash after revolver", "m"),
            ("available", "Cash available for the sweep", "m"), ("sweep", "Term loan B cash sweep", "m"),
            ("cash", "Closing cash", "m"), ("rev_bal", "Revolver balance", "m"), ("tlb_bal", "Term loan B balance", "m"),
            ("notes_bal", "Senior notes balance", "m"), ("total_debt", "Total debt", "m"), ("net_debt", "Net debt", "m"),
            ("@", "Credit statistics"), ("total_leverage", "Total debt / PF EBITDA", "x2"),
            ("net_leverage", "Net debt / PF EBITDA", "x2"),
        ]
        if cov_from is None:
            spec.append(("cov_schedule", "Covenant schedule (set at close)", "x2"))
        spec += [
            ("cov_max", "Covenant: maximum net leverage", "x2"), ("headroom", "Covenant headroom (EBITDA cushion)", "pct"),
            ("breach", "Covenant breach (1 = yes)", "int"), ("coverage", "PF EBITDA / net cash interest", "x"),
            ("liquidity", "Liquidity (cash + undrawn revolver)", "m"),
            ("@", "Balance sheet"), ("bs_cash", "Cash", "m"), ("noa", "Net operating assets (excl. cash, debt)", "m"),
            ("goodwill", "Goodwill and acquired intangibles", "m"), ("dff", "Deferred financing fees", "m"),
            ("total_assets", "Total assets", "m"), ("bs_revolver", "Revolver", "m"), ("bs_tlb", "Term loan B", "m"),
            ("bs_notes", "Senior notes", "m"), ("equity_bv", "Shareholders' equity", "m"),
            ("total_le", "Total liabilities and equity", "m"), ("bs_check", "Balance check (assets - L&E)", "m1"),
            ("@", "Returns"), ("equity_cf", "Sponsor equity cash flows", "m"),
        ]
        hdr = r
        w.put(f"A{hdr}", "", "label")
        for i, c in enumerate(YC):
            w.put(f"{c}{hdr}", "Close" if i == 0 else f"Year {i}", "label", bold=True, align="right")
            w.ws[f"{c}{hdr}"].border = Border(bottom=THIN)
        r = hdr + 1
        fmts = {}
        for item in spec:
            if item[0] == "@":
                w.put(f"A{r}", item[1], "label", bold=True)
            else:
                R[item[0]] = r
                fmts[item[0]] = item[2]
                w.put(f"A{r}", item[1], "label")
            r += 1

        def put(key, col, formula, style="calc"):
            w.put(f"{col}{R[key]}", formula, style, fmts[key])

        for i, c in enumerate(YC):
            p = YC[i - 1] if i else None
            if i == 0:
                put("year", c, 0)
                put("revenue", c, f"={S['rev_ltm']}")
                put("adj_margin", c, f"={c}{R['adj_ebitda']}/{c}{R['revenue']}")
                put("adj_ebitda", c, f"={S['adj_ltm']}")
                put("cash_comp", c, f"={S['cc_ltm']}")
                put("pf_ebitda", c, f"={S['pf_ltm']}")
                put("pf_margin", c, f"={c}{R['pf_ebitda']}/{c}{R['revenue']}")
                put("cash", c, "=Min_Cash")
                put("rev_bal", c, f"={S['src_revolver']}")
                put("tlb_bal", c, f"={S['src_tlb']}")
                put("notes_bal", c, f"={S['src_notes']}")
                put("noa", c, f"={T['equity']}-{S['cash0']}+{S['debt0']}")
                put("goodwill", c, f"={S['eq_purchase']}-{T['equity']}")
                put("dff", c, f"={S['use_fin']}")
                put("equity_bv", c, f"={S['src_equity']}-{S['use_adv']}")
            else:
                put("year", c, f"={p}{R['year']}+1")
                put("growth", c, f"={q('Inputs', c + str(cr['growth']))}", "link")
                put("revenue", c, f"={p}{R['revenue']}*(1+{c}{R['growth']})")
                put("adj_margin", c, f"=$C${R['adj_margin']}+{q('Inputs', c + str(cr['margin']))}")
                put("adj_ebitda", c, f"={c}{R['revenue']}*{c}{R['adj_margin']}")
                put("cash_comp", c, f"=CC_Pct*{c}{R['revenue']}")
                put("pf_ebitda", c, f"={c}{R['adj_ebitda']}-{c}{R['cash_comp']}")
                put("pf_margin", c, f"={c}{R['pf_ebitda']}/{c}{R['revenue']}")
                put("d_and_a", c, f"=DA_Pct*{c}{R['revenue']}")
                put("ebit", c, f"={c}{R['pf_ebitda']}-{c}{R['d_and_a']}")
                put("base_rate", c, f"={q('Inputs', c + str(self.base_rate_row))}", "link")
                put("rate_revolver", c, f"={c}{R['base_rate']}+Rev_Spread")
                put("rate_tlb", c, f"={c}{R['base_rate']}+TLB_Spread+IF(AND({refi}=1,{c}{R['year']}>=Refi_Year),"
                                   f"Refi_Step_Up,0)")
                put("int_revolver", c, f"={p}{R['rev_bal']}*{c}{R['rate_revolver']}")
                put("commitment_fee", c, f"=(Rev_Commitment-{p}{R['rev_bal']})*Rev_Fee")
                put("int_tlb", c, f"={p}{R['tlb_bal']}*{c}{R['rate_tlb']}")
                put("int_notes", c, f"={p}{R['notes_bal']}*Notes_Coupon")
                put("int_income", c, f"={p}{R['cash']}*Cash_Yield")
                put("net_interest", c, f"={c}{R['int_revolver']}+{c}{R['commitment_fee']}+{c}{R['int_tlb']}"
                                       f"+{c}{R['int_notes']}-{c}{R['int_income']}")
                put("fee_amort", c, f"=IF({c}{R['year']}<=Fee_Amort_Years,{S['use_fin']}/Fee_Amort_Years,0)")
                put("amend_fee", c, f"=IF(AND({refi}=1,{c}{R['year']}=Refi_Year),Refi_Fee_Pct*{p}{R['tlb_bal']},0)")
                put("ebt", c, f"={c}{R['ebit']}-{c}{R['net_interest']}-{c}{R['fee_amort']}-{c}{R['amend_fee']}")
                put("tax", c, f"=MAX(0,{c}{R['ebt']})*Tax_Rate")
                put("net_income", c, f"={c}{R['ebt']}-{c}{R['tax']}")
                put("d_nwc", c, f"=NWC_Pct*({c}{R['revenue']}-{p}{R['revenue']})")
                put("cfo", c, f"={c}{R['net_income']}+{c}{R['d_and_a']}+{c}{R['fee_amort']}-{c}{R['d_nwc']}")
                put("capex", c, f"=Capex_Pct*{c}{R['revenue']}")
                put("fcf", c, f"={c}{R['cfo']}-{c}{R['capex']}")
                put("mandatory", c, f"=MIN({p}{R['tlb_bal']},TLB_Amort*$C${R['tlb_bal']})")
                put("pre_cash", c, f"={p}{R['cash']}+{c}{R['fcf']}-{c}{R['mandatory']}")
                put("draw", c, f"=MAX(0,MIN(Rev_Commitment-{p}{R['rev_bal']},Min_Cash-{c}{R['pre_cash']}))")
                put("repay", c, f"=MIN({p}{R['rev_bal']},MAX(0,{c}{R['pre_cash']}-Min_Cash))")
                put("post_revolver", c, f"={c}{R['pre_cash']}+{c}{R['draw']}-{c}{R['repay']}")
                put("available", c, f"=MAX(0,{c}{R['post_revolver']}-Min_Cash)")
                put("sweep", c, f"=MIN({p}{R['tlb_bal']}-{c}{R['mandatory']},Sweep_Pct*{c}{R['available']})")
                put("cash", c, f"={c}{R['post_revolver']}-{c}{R['sweep']}")
                put("rev_bal", c, f"={p}{R['rev_bal']}+{c}{R['draw']}-{c}{R['repay']}")
                put("tlb_bal", c, f"={p}{R['tlb_bal']}-{c}{R['mandatory']}-{c}{R['sweep']}")
                put("notes_bal", c, f"={p}{R['notes_bal']}")
                if cov_from is None:
                    put("cov_schedule", c, f"=ROUND($C${R['net_leverage']}/(1-Cov_Cushion)*4,0)/4"
                                           f"-Cov_Step_Down*({c}{R['year']}-1)")
                    sched = f"{c}{R['cov_schedule']}"
                else:
                    sched = q(cov_from.sheet, f"{c}{cov_from.rows['cov_schedule']}")
                put("cov_max", c, f"={sched}+IF(AND({refi}=1,{c}{R['year']}>=Refi_Year),Refi_Cov_Reset,0)",
                    "calc" if cov_from is None else "link")
                put("headroom", c, f"=IF({c}{R['pf_ebitda']}>0,1-{c}{R['net_debt']}/({c}{R['cov_max']}*"
                                   f"{c}{R['pf_ebitda']}),-1)")
                put("breach", c, f"=IF({c}{R['net_leverage']}>{c}{R['cov_max']},1,0)")
                put("coverage", c, f"=IF({c}{R['net_interest']}>0,{c}{R['pf_ebitda']}/{c}{R['net_interest']},\"n.m.\")")
                put("liquidity", c, f"={c}{R['cash']}+Rev_Commitment-{c}{R['rev_bal']}")
                put("noa", c, f"={p}{R['noa']}+{c}{R['capex']}-{c}{R['d_and_a']}+{c}{R['d_nwc']}")
                put("goodwill", c, f"={p}{R['goodwill']}")
                put("dff", c, f"={p}{R['dff']}-{c}{R['fee_amort']}")
                put("equity_bv", c, f"={p}{R['equity_bv']}+{c}{R['net_income']}")
            put("total_debt", c, f"={c}{R['rev_bal']}+{c}{R['tlb_bal']}+{c}{R['notes_bal']}")
            put("net_debt", c, f"={c}{R['total_debt']}-{c}{R['cash']}")
            put("total_leverage", c, f"=IF({c}{R['pf_ebitda']}>0,{c}{R['total_debt']}/{c}{R['pf_ebitda']},99)")
            put("net_leverage", c, f"=IF({c}{R['pf_ebitda']}>0,{c}{R['net_debt']}/{c}{R['pf_ebitda']},99)")
            put("bs_cash", c, f"={c}{R['cash']}")
            put("total_assets", c, f"={c}{R['bs_cash']}+{c}{R['noa']}+{c}{R['goodwill']}+{c}{R['dff']}")
            put("bs_revolver", c, f"={c}{R['rev_bal']}")
            put("bs_tlb", c, f"={c}{R['tlb_bal']}")
            put("bs_notes", c, f"={c}{R['notes_bal']}")
            put("total_le", c, f"={c}{R['bs_revolver']}+{c}{R['bs_tlb']}+{c}{R['bs_notes']}+{c}{R['equity_bv']}")
            put("bs_check", c, f"={c}{R['total_assets']}-{c}{R['total_le']}")
        # returns block (scalars in column C) ---------------------------------
        r = R["equity_cf"] + 1
        ret = [
            ("exit_pf", "Exit-year PF EBITDA", f"=H{R['pf_ebitda']}", "m"),
            ("exit_multiple", "Exit multiple", f"={S['exit_mult']}", "x"),
            ("exit_ev", "Exit enterprise value", None, "m"),
            ("exit_net_debt", "Less: net debt at exit", f"=H{R['net_debt']}", "m"),
            ("exit_equity", "Exit equity value", None, "m"),
            ("mip", "Less: management incentive", None, "m"),
            ("sponsor_exit", "Sponsor proceeds", None, "m"),
            ("equity_in", "Sponsor equity invested", f"={S['src_equity']}", "m"),
            ("moic", "MOIC", None, "x2"),
            ("irr", "IRR (Excel IRR on the cash flows)", None, "pct2"),
            ("irr_check", "IRR check: MOIC^(1/years) - 1", None, "pct2"),
        ]
        for key, lab, _, _ in ret:
            b.scalars[key] = f"C{r}"
            w.put(f"A{r}", lab, "label", bold=key in ("irr", "moic"))
            r += 1
        S = b.scalars
        ret_f = {
            "exit_ev": f"={S['exit_pf']}*{S['exit_multiple']}",
            "exit_equity": f"={S['exit_ev']}-{S['exit_net_debt']}",
            "mip": f"=MIP_Pct*MAX(0,{S['exit_equity']}-{S['equity_in']})",
            "sponsor_exit": f"={S['exit_equity']}-{S['mip']}",
            "moic": f"={S['sponsor_exit']}/{S['equity_in']}",
            "irr": f"=IF({S['sponsor_exit']}<=0,-1,IRR(C{R['equity_cf']}:H{R['equity_cf']}))",
            "irr_check": f"=IF({S['sponsor_exit']}<=0,-1,{S['moic']}^(1/Hold_Years)-1)",
        }
        for key, lab, f, fmt in ret:
            w.put(S[key], ret_f.get(key, f), "calc", fmt, bold=key in ("irr", "moic"))
        for i, c in enumerate(YC):
            w.put(f"{c}{R['equity_cf']}", f"=-{S['equity_in']}" if i == 0 else
                  f"=IF({c}{R['year']}=Hold_Years,{S['sponsor_exit']},0)", "calc", "m")
        b.end_row = r
        return b

    def model_sheets(self):
        base = None
        for key in ("base", "downside", "refi"):
            label = self.a.cases[key].label
            w = Writer(self.wb, {"base": "Base", "downside": "Downside", "refi": "Refi"}[key])
            w.title(f"LBO: {label} case", "Interest on opening balances (no circularity). PF EBITDA = adj. EBITDA less "
                                         "cash compensation replacing stock comp; debt, covenants and exit use it.")
            b = self.model_block(w, 3, f"{label} case: term loan {self.a.tlb_multiple:.2f}x PF EBITDA", key,
                                 "=TLB_Multiple", base)
            w.ws.freeze_panes = "C3"
            self.blocks[key] = b
            if key == "base":
                base = b
        w = Writer(self.wb, "Leverage")
        w.title("Leverage variants of the base case", "Same model, term loan multiple = input plus the step on the "
                                                       "Inputs sheet. Feeds the leverage table in Sensitivity.")
        top = 3
        for i, step in enumerate(self.a.tlb_steps):
            col = YC[1 + i]
            b = self.model_block(w, top, f"Variant {i + 1}: term loan multiple = input {step:+.2f}x", "base",
                                 f"=TLB_Multiple+{q('Inputs', col + str(self.tlb_steps_row))}", base)
            self.blocks[f"lev{i}"] = b
            top = b.end_row + 2

    # ------------------------------------------------------------------ S&U
    def sources_uses(self):
        b = self.blocks["base"]
        w = Writer(self.wb, "S&U", {"A": 46, "B": 14, "C": 14, "D": 12})
        w.title("Sources and uses (base case)", "Links to the Base sheet.", 4)
        rows = [("Offer price per share ($)", "offer", "px"), ("Premium to unaffected price", None, "pct"),
                ("Equity purchase price", "eq_purchase", "m"), ("Enterprise value", "ev", "m"),
                ("EV / LTM revenue", "ev_rev", "x"), ("EV / LTM adj. EBITDA", "ev_adj", "x"),
                ("EV / LTM PF EBITDA", "entry_pf", "x")]
        r = 3
        w.section(r, "Purchase price", 4)
        r += 1
        for label, key, fmt in rows:
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", f"={b.ref(key)}" if key else "=Premium", "link", fmt)
            r += 1
        r += 1
        w.section(r, "Sources", 4)
        w.put(f"C{r}", "$m", "label", bold=True, align="right")
        w.put(f"D{r}", "% total", "label", bold=True, align="right")
        r += 1
        start = r
        for label, key in (("Revolver", "src_revolver"), ("Term loan B", "src_tlb"), ("Senior notes", "src_notes"),
                           ("Existing cash used", "src_cash"), ("Sponsor equity", "src_equity")):
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", f"={b.ref(key)}", "link", "m")
            w.put(f"D{r}", f"=C{r}/{b.ref('src_total')}", "calc", "pct")
            r += 1
        w.put(f"A{r}", "Total sources", "label", bold=True)
        w.put(f"C{r}", f"=SUM(C{start}:C{r - 1})", "calc", "m", bold=True)
        r += 2
        w.section(r, "Uses", 4)
        r += 1
        start = r
        for label, key in (("Purchase of equity", "use_equity"), ("Refinance existing debt", "use_refi"),
                           ("Advisory and deal fees", "use_adv"), ("Financing fees", "use_fin")):
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", f"={b.ref(key)}", "link", "m")
            w.put(f"D{r}", f"=C{r}/{b.ref('use_total')}", "calc", "pct")
            r += 1
        w.put(f"A{r}", "Total uses", "label", bold=True)
        w.put(f"C{r}", f"=SUM(C{start}:C{r - 1})", "calc", "m", bold=True)
        r += 2
        w.put(f"A{r}", "Total debt / LTM PF EBITDA at close", "label")
        w.put(f"C{r}", f"={b.ref('lev_close')}", "link", "x2")

    # ------------------------------------------------------------------ Sensitivity
    def sensitivity(self):
        b = self.blocks["base"]
        w = Writer(self.wb, "Sensitivity", {"A": 34, "B": 22, "C": 16, **{c: 12 for c in YC[3:]}, "D": 12,
                                            "I": 15})
        w.title("Sensitivities", "Closed form from the Base sheet: debt is sized on PF EBITDA, so a different entry "
                                 "price changes only the equity cheque and the advisory fee. Leverage table uses the "
                                 "Leverage sheet.", 9)
        S = {k: b.ref(k) for k in b.scalars}
        pf5, nd5 = b.ref("pf_ebitda", YEARS), b.ref("net_debt", YEARS)
        self.sens = {}
        for kind, top in (("irr", 4), ("moic", 13)):
            w.section(top, f"{'IRR' if kind == 'irr' else 'MOIC'}: entry multiple (rows) by exit multiple (columns), "
                           "x PF EBITDA", 9)
            hr = top + 1
            w.put(f"A{hr}", "Entry multiple", "label", bold=True)
            w.put(f"B{hr}", "Offer / share", "label", bold=True, align="right")
            w.put(f"C{hr}", "Equity cheque", "label", bold=True, align="right")
            er = hr + 1   # exit multiple row
            xr = hr + 2   # exit equity row
            w.put(f"A{er}", "Exit multiple", "label", bold=True)
            w.put(f"A{xr}", "Exit equity value", "label")
            for i, c in enumerate(YC[1:]):
                w.put(f"{c}{er}", f"={S['exit_mult']}+{q('Inputs', c + str(self.mult_steps_row))}", "calc", "x")
                w.put(f"{c}{xr}", f"={c}{er}*{pf5}-{nd5}", "calc", "m")
            for j, c_step in enumerate(YC[1:]):
                rr = xr + 1 + j
                w.put(f"A{rr}", f"={S['entry_pf']}+{q('Inputs', c_step + str(self.mult_steps_row))}", "calc", "x")
                w.put(f"B{rr}", f"=(A{rr}*{S['pf_ltm']}-{S['debt0']}+{S['cash0']})/{S['shares']}", "calc", "px")
                w.put(f"C{rr}", f"={S['src_equity']}+(A{rr}-{S['entry_pf']})*{S['pf_ltm']}*(1+Adv_Fee_Pct)",
                      "calc", "m")
                for i, c in enumerate(YC[1:]):
                    proceeds = f"({c}${xr}-MIP_Pct*MAX(0,{c}${xr}-$C{rr}))"
                    if kind == "irr":
                        f = f"=IF($C{rr}<=0,\"n.m.\",IF({proceeds}<=0,-1,({proceeds}/$C{rr})^(1/Hold_Years)-1))"
                        fmt = "pct"
                    else:
                        f = f"=IF($C{rr}<=0,\"n.m.\",{proceeds}/$C{rr})"
                        fmt = "x2"
                    w.put(f"{c}{rr}", f, "calc", fmt)
                    self.mark(f"sens.{kind}.{j}.{i}", "Sensitivity", f"{c}{rr}")
                self.mark(f"sens.price.{j}", "Sensitivity", f"B{rr}")
            self.sens[kind] = (xr + 1, xr + 5)
        # leverage
        top = 22
        w.section(top, "IRR by term loan size (rows) and exit multiple (columns); Leverage sheet", 9)
        hr = top + 1
        w.put(f"A{hr}", "Term loan B (x PF EBITDA)", "label", bold=True)
        w.put(f"B{hr}", "Total debt / PF EBITDA", "label", bold=True)
        w.put(f"C{hr}", "Equity cheque", "label", bold=True)
        w.put(f"I{hr}", "Year-1 coverage", "label", bold=True)
        w.put(f"A{hr + 1}", "Exit multiple", "label", bold=True)
        for i, c in enumerate(YC[1:]):
            w.put(f"{c}{hr + 1}", f"={S['exit_mult']}+{q('Inputs', c + str(self.mult_steps_row))}", "calc", "x")
        for j in range(len(self.a.tlb_steps)):
            lb = self.blocks[f"lev{j}"]
            L = {k: lb.ref(k) for k in lb.scalars}
            rr = hr + 2 + j
            w.put(f"A{rr}", f"={L['tlb_mult']}", "link", "x2")
            w.put(f"B{rr}", f"={L['lev_close']}", "link", "x2")
            w.put(f"C{rr}", f"={L['equity_in']}", "link", "m")
            w.put(f"I{rr}", f"={lb.ref('coverage', 1)}", "link", "x")
            for i, c in enumerate(YC[1:]):
                ee = f"({c}${hr + 1}*{lb.ref('pf_ebitda', YEARS)}-{lb.ref('net_debt', YEARS)})"
                proceeds = f"({ee}-MIP_Pct*MAX(0,{ee}-$C{rr}))"
                w.put(f"{c}{rr}", f"=IF({proceeds}<=0,-1,({proceeds}/$C{rr})^(1/Hold_Years)-1)", "calc", "pct")
                self.mark(f"lev.irr.{j}.{i}", "Sensitivity", f"{c}{rr}")
        self.lev_rows = (hr + 2, hr + 1 + len(self.a.tlb_steps))
        # affordability
        top = hr + 3 + len(self.a.tlb_steps)
        w.section(top, "LBO affordability: highest offer price for a target IRR (exit multiple and debt held)", 9)
        r = top + 1
        for c, h in zip(("A", "B", "C", "D", "E"), ("Target IRR", "Max. equity", "Max. EV", "Price / share",
                                                     "Premium")):
            w.put(f"{c}{r}", h, "label", bold=True)
        self.afford = {}
        for nm in ("IRR_Low", "IRR_High"):
            r += 1
            debt = f"({S['src_revolver']}+{S['src_tlb']}+{S['src_notes']})"
            w.put(f"A{r}", f"={nm}", "link", "pct")
            w.put(f"B{r}", f"={S['exit_equity']}*(1-MIP_Pct)/((1+A{r})^Hold_Years-MIP_Pct)", "calc", "m")
            w.put(f"C{r}", f"=(B{r}-{S['use_fin']}+{debt}-Min_Cash)/(1+Adv_Fee_Pct)", "calc", "m")
            w.put(f"D{r}", f"=(C{r}-{S['debt0']}+{S['cash0']})/{S['shares']}", "calc", "px")
            w.put(f"E{r}", f"=D{r}/{self.tgt['price']}-1", "calc", "pct")
            self.afford[nm] = w.ref(f"D{r}")
            self.mark(f"afford.{nm}", "Sensitivity", f"D{r}")

    # ------------------------------------------------------------------ Football
    def football(self):
        T, b = self.tgt, self.blocks["base"]
        w = Writer(self.wb, "Football", {"A": 44, "B": 13, "C": 13, "D": 13, "E": 60})
        w.title("Valuation summary ($ per share)", "Implied price = (multiple x target metric - debt + cash) / diluted "
                                                   "shares. Ranges are 25th-75th percentiles.", 5)
        r = 3
        for c, h in zip("ABCDE", ("Method", "Low", "High", "Midpoint", "Basis")):
            w.put(f"{c}{r}", h, "label", bold=True)
        per_share = "(({m})*{metric}-{debt}+{cash})/{shares}"

        def ps(mult, metric):
            return per_share.format(m=mult, metric=metric, debt=T["debt"], cash=T["cash"], shares=T["shares"])

        rows = [
            ("52-week trading range", f"={T['low']}", f"={T['high']}", "Share price history"),
            ("Trading comps: EV / LTM revenue", "=" + ps(self.comps_ref("W", "25th percentile"), T["revenue"]),
             "=" + ps(self.comps_ref("W", "75th percentile"), T["revenue"]), "Comps quartiles x target LTM revenue"),
            ("Trading comps: EV / LTM adj. EBITDA", "=" + ps(self.comps_ref("X", "25th percentile"), T["adj"]),
             "=" + ps(self.comps_ref("X", "75th percentile"), T["adj"]), "Comps quartiles x target LTM adj. EBITDA"),
            ("Precedents: EV / LTM revenue", "=" + ps(self.prec_ref("AA", "25th percentile"), T["revenue"]),
             "=" + ps(self.prec_ref("AA", "75th percentile"), T["revenue"]), "Reconciled precedents"),
            ("Precedents: EV / LTM adj. EBITDA", "=" + ps(self.prec_ref("AB", "25th percentile"), T["adj"]),
             "=" + ps(self.prec_ref("AB", "75th percentile"), T["adj"]), "Reconciled precedents"),
            ("Precedent premiums", f"={T['price']}*(1+{self.prec_ref('Q', '25th percentile')})",
             f"={T['price']}*(1+{self.prec_ref('Q', '75th percentile')})", "Stated premiums (mixed reference prices)"),
            ("LBO at the target IRR band", f"={self.afford['IRR_High']}", f"={self.afford['IRR_Low']}",
             "Sponsor affordability, base case"),
        ]
        self.football_rows = {}
        for i, (label, lo, hi, basis) in enumerate(rows):
            r += 1
            w.put(f"A{r}", label, "label")
            w.put(f"B{r}", f"=MIN({lo[1:]},{hi[1:]})", "calc", "px")
            w.put(f"C{r}", f"=MAX({lo[1:]},{hi[1:]})", "calc", "px")
            w.put(f"D{r}", f"=(B{r}+C{r})/2", "calc", "px")
            w.put(f"E{r}", basis, "note")
            self.football_rows[label] = r
            self.mark(f"football.{i}.low", "Football", f"B{r}")
            self.mark(f"football.{i}.high", "Football", f"C{r}")
        r += 2
        w.put(f"A{r}", "Unaffected share price", "label")
        w.put(f"B{r}", f"={T['price']}", "link", "px")
        r += 1
        w.put(f"A{r}", "Offer price (base case)", "label", bold=True)
        w.put(f"B{r}", f"={b.ref('offer')}", "link", "px", bold=True)
        self.football_n = len(rows)

    # ------------------------------------------------------------------ Merger
    def merger(self):
        T, b, A = self.tgt, self.blocks["base"], self.acq
        w = Writer(self.wb, "Merger", {"A": 50, "B": 14, **{c: 12 for c in YC}})
        w.title(f"Merger consequences: {A.name} ({A.ticker}) acquires {self.t.name}",
                "EPS on LTM pre-tax income taxed at one normalised rate, so one-off tax items do not drive the "
                "answer. Full run-rate synergies, no phasing.")
        r = 3
        w.section(r, "Acquirer inputs (SEC XBRL, prices)")
        r += 1
        acq = {}
        for key, label, val, fmt, src in (
                ("price", "Acquirer share price ($)", A.price, "px", f"Last close on {A.price_as_of}"),
                ("shares", "Acquirer diluted shares (m)", A.shares, "m1", A.shares_source),
                ("pretax", "Acquirer LTM pre-tax income", A.pretax_income, "m", A.pretax_source)):
            w.put(f"A{r}", label, "label")
            w.put(f"C{r}", val, "input", fmt)
            w.put(f"D{r}", src, "note")
            acq[key] = f"C{r}"
            r += 1
        r += 1
        w.section(r, "Transaction")
        r += 1
        m = {}
        lines = [
            ("offer", "Offer price per share (as in the LBO)", f"={b.ref('offer')}", "px", "link"),
            ("value", "Equity purchase price", f"={b.ref('eq_purchase')}", "m", "link"),
            ("stock", "Stock consideration", "=Merger_Stock_Pct*{value}", "m", "calc"),
            ("new_shares", "New acquirer shares issued (m)", "={stock}/" + acq["price"], "m1", "calc"),
            ("cash", "Cash consideration (new debt)", "=(1-Merger_Stock_Pct)*{value}", "m", "calc"),
            ("acq_e", "Acquirer normalised earnings", "=" + acq["pretax"] + "*(1-Merger_Tax)", "m", "calc"),
            ("tgt_e", "Target normalised earnings", f"={T['pretax']}*(1-Merger_Tax)", "m", "calc"),
            ("syn", "After-tax synergies", "=Merger_Synergies*(1-Merger_Tax)", "m", "calc"),
            ("interest", "After-tax interest on new debt", "={cash}*Merger_Debt_Rate*(1-Merger_Tax)", "m", "calc"),
            ("amort", "After-tax amortisation of acquired intangibles",
             "={value}*Merger_Intang_Pct/Merger_Intang_Life*(1-Merger_Tax)", "m", "calc"),
            ("pf_e", "Pro forma earnings", "={acq_e}+{tgt_e}+{syn}-{interest}-{amort}", "m", "calc"),
            ("eps_sa", "Acquirer standalone EPS ($)", "={acq_e}/" + acq["shares"], "n2", "calc"),
            ("pf_shares", "Pro forma shares (m)", "=" + acq["shares"] + "+{new_shares}", "m1", "calc"),
            ("pf_eps", "Pro forma EPS ($)", "={pf_e}/{pf_shares}", "n2", "calc"),
            ("accretion", "Accretion / (dilution)", "={pf_eps}/{eps_sa}-1", "pct", "calc"),
            ("breakeven", "Pre-tax synergies for zero accretion", "=({eps_sa}*{pf_shares}-({pf_e}-{syn}))/(1-Merger_Tax)",
             "m", "calc"),
            ("ownership", "Acquirer holders' share of the combined company", "=" + acq["shares"] + "/{pf_shares}",
             "pct", "calc"),
        ]
        for key, *_ in lines:
            m[key] = f"C{r}"
            r += 1
        r0 = r - len(lines)
        for i, (key, label, f, fmt, style) in enumerate(lines):
            w.put(f"A{r0 + i}", label, "label", bold=key in ("accretion", "breakeven"))
            w.put(m[key], f.format(**m), style, fmt, bold=key in ("accretion", "breakeven"))
            self.mark(f"merger.{key}", "Merger", m[key])
        r += 1
        w.section(r, "Accretion / (dilution): stock consideration (rows) by pre-tax synergies (columns)")
        r += 1
        w.put(f"A{r}", "Stock consideration", "label", bold=True)
        hdr = r
        for i, c in enumerate(YC[1:]):
            w.put(f"{c}{hdr}", f"={q('Inputs', c + str(self.merger_syn_row))}", "link", "m")
        for j, c_in in enumerate(YC[1:]):
            rr = hdr + 1 + j
            w.put(f"A{rr}", f"={q('Inputs', c_in + str(self.merger_stock_row))}", "link", "pct")
            for i, c in enumerate(YC[1:]):
                earn = (f"({m['acq_e']}+{m['tgt_e']}+{c}${hdr}*(1-Merger_Tax)-(1-$A{rr})*{m['value']}*Merger_Debt_Rate"
                        f"*(1-Merger_Tax)-{m['value']}*Merger_Intang_Pct/Merger_Intang_Life*(1-Merger_Tax))")
                shares = f"({acq['shares']}+$A{rr}*{m['value']}/{acq['price']})"
                w.put(f"{c}{rr}", f"=({earn}/{shares})/{m['eps_sa']}-1", "calc", "pct")
                self.mark(f"merger.grid.{j}.{i}", "Merger", f"{c}{rr}")

    # ------------------------------------------------------------------ Summary
    def summary(self):
        w = Writer(self.wb, "Summary", {"A": 44, "B": 4, "C": 16, "D": 16, "E": 16})
        w.title("Cases side by side", "Links to the case sheets.", 5)
        r = 3
        for c, key in zip(("C", "D", "E"), ("base", "downside", "refi")):
            w.put(f"{c}{r}", self.a.cases[key].label, "label", bold=True, align="right")
        items = [
            ("Offer price per share ($)", lambda b: f"={b.ref('offer')}", "px"),
            ("Enterprise value", lambda b: f"={b.ref('ev')}", "m"),
            ("Entry EV / LTM PF EBITDA", lambda b: f"={b.ref('entry_pf')}", "x"),
            ("Sponsor equity", lambda b: f"={b.ref('src_equity')}", "m"),
            ("Total debt / PF EBITDA at close", lambda b: f"={b.ref('lev_close')}", "x2"),
            ("Year-5 revenue", lambda b: f"={b.ref('revenue', YEARS)}", "m"),
            ("Year-5 PF EBITDA", lambda b: f"={b.ref('pf_ebitda', YEARS)}", "m"),
            ("Cumulative free cash flow", lambda b: f"=SUM({q(b.sheet, b.cell('fcf', 1))}:{q(b.sheet, b.cell('fcf', YEARS)).split('!')[1]})", "m"),
            ("Net debt at exit", lambda b: f"={b.ref('net_debt', YEARS)}", "m"),
            ("Peak net leverage", lambda b: f"=MAX({q(b.sheet, b.cell('net_leverage', 1))}:{q(b.sheet, b.cell('net_leverage', YEARS)).split('!')[1]})", "x2"),
            ("Minimum covenant headroom", lambda b: f"=MIN({q(b.sheet, b.cell('headroom', 1))}:{q(b.sheet, b.cell('headroom', YEARS)).split('!')[1]})", "pct"),
            ("Years in breach", lambda b: f"=SUM({q(b.sheet, b.cell('breach', 1))}:{q(b.sheet, b.cell('breach', YEARS)).split('!')[1]})", "int"),
            ("Minimum liquidity", lambda b: f"=MIN({q(b.sheet, b.cell('liquidity', 1))}:{q(b.sheet, b.cell('liquidity', YEARS)).split('!')[1]})", "m"),
            ("Exit equity value", lambda b: f"={b.ref('exit_equity')}", "m"),
            ("MOIC", lambda b: f"={b.ref('moic')}", "x2"),
            ("IRR", lambda b: f"={b.ref('irr')}", "pct"),
        ]
        for label, fn, fmt in items:
            r += 1
            w.put(f"A{r}", label, "label", bold=label in ("IRR", "MOIC"))
            for c, key in zip(("C", "D", "E"), ("base", "downside", "refi")):
                w.put(f"{c}{r}", fn(self.blocks[key]), "link", fmt, bold=label in ("IRR", "MOIC"))
                self.mark(f"summary.{key}.{label}", "Summary", f"{c}{r}")

    # ------------------------------------------------------------------ Checks
    def checks(self):
        w = Writer(self.wb, "Checks", {"A": 70, "B": 14, "C": 12, "D": 10})
        w.title("Checks", "Each structural check returns 0 when it passes. Flags below are business warnings, not "
                          "model errors.", 4)
        r = 3
        for c, h in zip("ABCD", ("Check", "Value", "Tolerance", "Error")):
            w.put(f"{c}{r}", h, "label", bold=True)
        rows = []

        def rng(b: Block, key: str, y0: int = 0) -> str:
            return f"{q(b.sheet, b.cell(key, y0))}:{q(b.sheet, b.cell(key, YEARS)).split('!')[1]}"

        for key, b in self.blocks.items():
            name = {"base": "Base", "downside": "Downside", "refi": "Refi"}.get(key, f"Leverage variant {key[3:]}")
            rows += [
                (f"{name}: balance sheet balances (sum of |check|, all years)", f"=SUMPRODUCT(ABS({rng(b, 'bs_check')}))", 0.001),
                (f"{name}: sources equal uses", f"=ABS({b.ref('su_check')})", 0.001),
                (f"{name}: no negative debt balance", f"=-MIN(0,MIN({rng(b, 'rev_bal')}),MIN({rng(b, 'tlb_bal')}),"
                                                     f"MIN({rng(b, 'notes_bal')}))", 0.001),
                (f"{name}: revolver within commitment", f"=MAX(0,MAX({rng(b, 'rev_bal')})-Rev_Commitment)", 0.001),
                (f"{name}: Excel IRR equals MOIC^(1/years) - 1", f"=ABS({b.ref('irr')}-{b.ref('irr_check')})", 1e-6),
            ]
        base = self.blocks["base"]
        mid = len(self.a.multiple_steps) // 2
        rows += [
            ("Sensitivity: centre of the IRR grid equals base IRR",
             f"=ABS({q('Sensitivity', self.cellmap[f'sens.irr.{mid}.{mid}'][1])}-{base.ref('irr')})", 1e-9),
        ]
        zero_step = [i for i, s in enumerate(self.a.tlb_steps) if abs(s) < 1e-12]
        if zero_step:
            lb = self.blocks[f"lev{zero_step[0]}"]
            rows.append(("Leverage variant with a zero step equals base IRR",
                         f"=ABS({lb.ref('irr')}-{base.ref('irr')})", 1e-9))
        f0, f1 = self.prec_rows
        c0, c1 = self.comps_rows
        rows += [
            ("Precedents: every deal has an https source", f"=ABS({self.prec_count}-{self.prec_sourced})", 0),
            ("Comps: at least five companies with an EV / revenue multiple",
             f"=IF(COUNT('Comps'!$W${c0}:$W${c1})>=5,0,1)", 0),
            ("Football: every range is numeric (no missing inputs)",
             f"=IF(COUNT('Football'!$B${min(self.football_rows.values())}:$C${max(self.football_rows.values())})="
             f"{2 * len(self.football_rows)},0,1)", 0),
        ]
        start = r + 1
        for label, f, tol in rows:
            r += 1
            w.put(f"A{r}", label, "label")
            w.put(f"B{r}", f, "calc", "0.000000")
            w.put(f"C{r}", tol, "calc", "0.000000")
            w.put(f"D{r}", f"=IF(B{r}<=C{r},0,1)", "calc", "int")
        r += 2
        w.put(f"A{r}", "Total errors", "label", bold=True)
        w.put(f"D{r}", f"=SUM(D{start}:D{r - 2})", "calc", "int", bold=True)
        self.mark("checks.total", "Checks", f"D{r}")
        r += 2
        w.section(r, "Flags (business warnings)", 4)
        flags = []
        for key in ("base", "downside", "refi"):
            b = self.blocks[key]
            label = self.a.cases[key].label
            flags += [
                (f"{label}: years in covenant breach", f"=SUM({rng(b, 'breach', 1)})"),
                (f"{label}: peak revolver drawn ($m)", f"=MAX({rng(b, 'rev_bal')})"),
                (f"{label}: years with cash below minimum", f"=SUMPRODUCT(--({rng(b, 'cash', 1)}<Min_Cash-0.001))"),
            ]
        flags += [("Precedents kept out of the statistics (headline gap > 10%)", f"={self.prec_excluded}"),
                  ("Comps with adj. EBITDA <= 0 (EV / EBITDA n.m.)",
                   f"=COUNTIF('Comps'!$X${c0}:$X${c1},\"n.m.\")")]
        for label, f in flags:
            r += 1
            w.put(f"A{r}", label, "label")
            w.put(f"B{r}", f, "calc", "#,##0")

    def build(self, path: Path) -> BuildResult:
        self.cover()
        self.inputs()
        self.target()
        self.comps_sheet()
        self.precedents_sheet()
        self.model_sheets()
        self.sources_uses()
        self.sensitivity()
        self.football()
        self.merger()
        self.summary()
        self.checks()
        order = ["Cover", "Summary", "Inputs", "Target", "Comps", "Precedents", "S&U", "Base", "Downside", "Refi",
                 "Sensitivity", "Football", "Merger", "Leverage", "Checks"]
        self.wb._sheets = [self.wb[n] for n in order]
        for key, b in self.blocks.items():
            for k, cell in b.scalars.items():
                self.mark(f"{key}.{k}", b.sheet, cell)
            for k, row in b.rows.items():
                for y, c in enumerate(YC):
                    self.mark(f"{key}.row.{k}.{y}", b.sheet, f"{c}{row}")
        self.wb.calculation.fullCalcOnLoad = True
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(path)
        return BuildResult(path, self.cellmap, self.blocks)


def build(path: Path, target: Target, a: Assumptions, ma: MergerAssumptions, comps: pd.DataFrame,
          precedents: pd.DataFrame, acquirer: Acquirer, meta: dict) -> BuildResult:
    return Builder(target, a, ma, comps, precedents, acquirer, meta).build(path)
