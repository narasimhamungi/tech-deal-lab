"""Build everything from a snapshot: comps and precedents tables, the Python
LBO, the formula workbook, its recalculation and the cross-check, charts,
the facts summary (JSON and Markdown) and the IC memo."""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from techdeal import charts, comps, memo, precedents, valuation, verify
from techdeal import merger as mg
from techdeal.lbo import model
from techdeal.lbo import recalc as rc
from techdeal.lbo import workbook
from techdeal.lbo.inputs import YEARS, Target, load_assumptions
from techdeal.merger import Acquirer
from techdeal.settings import CONFIG_DIR

WORKBOOK_NAME = "tech_deal_lab.xlsx"


@dataclass
class BuildOutputs:
    out_dir: Path
    workbook: Path
    facts: dict
    verification: verify.Report | None
    engine: str | None
    files: list[Path]
    cellmap: dict


def _num(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _stats_dict(df: pd.DataFrame, cols: list[str]) -> dict:
    out = {}
    for stat, fn in (("p25", lambda s: s.quantile(0.25)), ("median", lambda s: s.quantile(0.5)),
                     ("p75", lambda s: s.quantile(0.75))):
        out[stat] = {c: _num(fn(pd.to_numeric(df[c], errors="coerce").dropna()))
                     if pd.to_numeric(df[c], errors="coerce").notna().any() else None for c in cols}
    return out


def _case_facts(run: model.Run, label: str) -> dict:
    hr = run.rows["headroom"][1:]
    min_hr = min(hr)
    liq = run.rows["liquidity"][1:]
    return {
        "label": label, "irr": run.irr, "moic": run.moic, "exit_ev": run.exit_ev, "exit_equity": run.exit_equity,
        "sponsor_exit": run.sponsor_exit, "exit_net_debt": run.exit_net_debt, "peak_net_leverage": run.max_net_leverage,
        "min_headroom": min_hr, "min_headroom_year": hr.index(min_hr) + 1, "breach_years": run.breach_years,
        "min_liquidity": min(liq), "cumulative_fcf": sum(run.rows["fcf"][1:]),
        "debt_repaid": run.rows["total_debt"][0] - run.rows["total_debt"][YEARS],
        "rows": {k: run.rows[k] for k in ("revenue", "pf_ebitda", "net_leverage", "cov_max", "headroom", "net_debt",
                                          "fcf", "cash", "rev_bal", "liquidity")},
    }


def value_creation(run: model.Run, a) -> dict:
    """Sponsor equity gain split into EBITDA growth (at the entry multiple),
    the change in multiple, net debt reduction, fees and the management
    incentive. The parts add up to proceeds less equity invested."""
    tx = run.tx
    e0, e5 = tx.pf_ebitda_ltm, run.rows["pf_ebitda"][YEARS]
    parts = {
        "ebitda_growth": (e5 - e0) * tx.entry_pf_multiple,
        "multiple": (run.exit_multiple - tx.entry_pf_multiple) * e5,
        "deleveraging": run.rows["net_debt"][0] - run.rows["net_debt"][YEARS],
        "fees": -(tx.adv_fee + tx.fin_fee),
        "mip": -run.mip,
    }
    parts["gain"] = run.sponsor_exit - tx.equity
    parts["residual"] = parts["gain"] - sum(v for k, v in parts.items() if k != "gain")
    return parts


def compute(snap: dict, config_dir: Path = CONFIG_DIR) -> dict:
    """Everything except files: returns a dict of inputs, tables and results."""
    u = snap["universe"]
    companies, prices = snap["companies"], snap["prices"]
    t = Target.from_record(companies[u["target"]], prices[u["target"]])
    a, ma = load_assumptions(config_dir)
    comp_tickers = [c for c in u["comps"] if c in companies and c in prices and c != u["target"]]
    cdf = comps.comps_table(companies, prices, comp_tickers)
    pdf = precedents.metrics_table(snap["precedents"]["deals"], snap["precedents"]["records"])
    acq = Acquirer.from_record(companies[u["acquirer"]], prices[u["acquirer"]])
    res = model.run_all(t, a)
    cstats = comps.quartiles(cdf)
    reg = comps.growth_regression(cdf)
    growth = t.revenue / t.prior_revenue - 1 if t.prior_revenue else None
    reg_implied = (reg["intercept"] + reg["slope"] * growth * 100) if (reg.get("slope") is not None and
                                                                       growth is not None) else None
    pstats = precedents.stats(pdf)
    fb = valuation.football(t, cstats, pstats, res.affordability, a.irr_band)
    t_pretax = mg.pretax(t.net_income, t.income_tax)
    mc = mg.consequences(acq, t_pretax, res.base.tx.equity_purchase, ma)
    mgrid = mg.grid(acq, t_pretax, res.base.tx.equity_purchase, ma)
    held = dataclasses.replace(a, exit_multiple=res.base.exit_multiple)
    cc_up = model.run(t, dataclasses.replace(held, cc_pct=a.cc_pct + 0.01), "base", res.covenant)
    mid = len(a.multiple_steps) // 2
    step = a.multiple_steps[mid + 1] - a.multiple_steps[mid] if len(a.multiple_steps) > mid + 1 else None
    return {"target": t, "assumptions": a, "merger_assumptions": ma, "comps": cdf, "precedents": pdf,
            "acquirer": acq, "results": res, "comps_stats": cstats, "regression": reg, "reg_implied": reg_implied,
            "growth": growth, "prec_stats": pstats, "football": fb, "target_pretax": t_pretax, "merger": mc,
            "merger_grid": mgrid, "irr_cc_up": cc_up.irr,
            "irr_exit_up": res.irr_grid[mid][mid + 1] if step else None, "exit_step": step}


def facts_from(c: dict, snap: dict, report: verify.Report | None, engine: str | None) -> dict:
    t, a, res, cdf, pdf = c["target"], c["assumptions"], c["results"], c["comps"], c["precedents"]
    tx = res.base.tx
    adj_margin = t.adj_ebitda / t.revenue
    fcf = (t.cfo - t.capex) if t.cfo is not None else None
    fcf_margin = fcf / t.revenue if fcf is not None else None
    ev_unaff = t.price * t.shares + t.debt - t.cash
    stat_cols = ["revenue_growth", "adj_ebitda_margin", "fcf_margin", "sbc_pct_revenue", "rule_of_40",
                 "ev_revenue", "ev_adj_ebitda"]
    comp_stats = _stats_dict(cdf, stat_cols)
    used = pdf[pdf["reconciles"]] if len(pdf) else pdf
    prec_stats = _stats_dict(used, ["ev_revenue", "ev_adj_ebitda", "revenue_growth"]) if len(used) else {}
    prem = pd.to_numeric(pdf["premium_pct"], errors="coerce").dropna() if len(pdf) else pd.Series(dtype=float)
    lo, hi = sorted(res.affordability)
    manifest = snap.get("manifest", {})
    return {
        "meta": {"target": t.name, "ticker": t.ticker, "ltm_end": t.ltm_end, "price_as_of": t.price_as_of,
                 "snapshot_as_of": manifest.get("as_of"), "synthetic": bool(manifest.get("synthetic")),
                 "note": manifest.get("note"), "acquirer": c["acquirer"].name, "acquirer_ticker": c["acquirer"].ticker,
                 "built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                 "snapshot_problems": manifest.get("problems", [])},
        "target": {"price": t.price, "high_52w": t.high_52w, "low_52w": t.low_52w, "shares": t.shares,
                   "revenue": t.revenue, "growth": c["growth"], "adj_ebitda": t.adj_ebitda, "adj_margin": adj_margin,
                   "pf_ebitda": tx.pf_ebitda_ltm, "pf_margin": tx.pf_ebitda_ltm / t.revenue, "sbc": t.sbc,
                   "sbc_pct": t.sbc / t.revenue, "fcf": fcf, "fcf_margin": fcf_margin,
                   "rule_of_40": (c["growth"] + fcf_margin) * 100 if c["growth"] is not None and fcf_margin is not None
                   else None, "cash": t.cash, "debt": t.debt, "ev_unaffected": ev_unaff,
                   "ev_revenue_unaffected": ev_unaff / t.revenue,
                   "ev_adj_unaffected": ev_unaff / t.adj_ebitda if t.adj_ebitda > 0 else None,
                   "pretax_income": c["target_pretax"], "net_income": t.net_income,
                   "operating_income": t.operating_income, "cfo": t.cfo},
        "history": snap["companies"][snap["universe"]["target"]].get("history", {}),
        "comps": {"n": len(cdf), "tickers": list(cdf.index), **comp_stats, "regression": c["regression"],
                  "reg_implied_ev_revenue": c["reg_implied"]},
        "precedents": {"n": len(pdf), "n_in_stats": int(pdf["reconciles"].sum()) if len(pdf) else 0,
                       "excluded": [i for i, r in pdf.iterrows() if not r["reconciles"]] if len(pdf) else [],
                       "headline_check": precedents.headline_check(pdf),
                       **prec_stats,
                       "premium": {"n": len(prem), "p25": _num(prem.quantile(0.25)) if len(prem) else None,
                                   "median": _num(prem.median()) if len(prem) else None,
                                   "p75": _num(prem.quantile(0.75)) if len(prem) else None}},
        "transaction": {"offer": tx.offer_price, "premium": a.premium, "equity_purchase": tx.equity_purchase,
                        "ev": tx.ev, "ev_revenue": tx.entry_ev_revenue, "ev_adj_ebitda": tx.entry_adj_multiple,
                        "entry_pf_multiple": tx.entry_pf_multiple, "exit_multiple": res.base.exit_multiple,
                        "tlb": tx.tlb, "notes": tx.notes, "revolver_commitment": a.rev_commitment,
                        "equity": tx.equity, "equity_pct": tx.equity / tx.sources, "adv_fee": tx.adv_fee,
                        "fin_fee": tx.fin_fee, "cash_used": tx.cash_used, "uses": tx.uses,
                        "existing_debt": t.debt, "lev_close": (tx.tlb + tx.notes + tx.revolver) / tx.pf_ebitda_ltm,
                        "tlb_multiple": a.tlb_multiple, "notes_multiple": a.notes_multiple,
                        "tlb_rate": a.base_rate[0] + a.tlb_spread, "tlb_spread": a.tlb_spread,
                        "notes_coupon": a.notes_coupon, "rev_spread": a.rev_spread, "base_rate": a.base_rate[0],
                        "sweep_pct": a.sweep_pct, "cc_pct": a.cc_pct, "mip_pct": a.mip_pct,
                        "min_cash": a.min_cash},
        "cases": {k: _case_facts(r, a.cases[k].label) for k, r in res.cases.items()},
        "covenant": res.covenant,
        "breach_point": model.breach_point(t, a, res.covenant),
        "refi": {"year": a.refi_year, "step_up": a.refi_step_up, "fee_pct": a.refi_fee_pct,
                 "reset": a.refi_cov_reset},
        "grid": {"entry": res.entry_multiples, "exit": res.exit_multiples, "prices": res.entry_prices,
                 "irr": res.irr_grid, "moic": res.moic_grid},
        "leverage": [{"tlb_multiple": m, "lev_close": (r.tx.tlb + r.tx.notes) / r.tx.pf_ebitda_ltm,
                      "equity": r.tx.equity, "irr": r.irr, "coverage_y1": r.rows["coverage"][1],
                      "irr_by_exit": row}
                     for (m, r), row in zip(res.leverage.items(), res.lev_irr_grid)],
        "affordability": {"irr_low": lo, "irr_high": hi, "price_at_low": res.affordability[lo],
                          "price_at_high": res.affordability[hi],
                          "premium_at_low": res.affordability[lo] / t.price - 1,
                          "premium_at_high": res.affordability[hi] / t.price - 1},
        "football": c["football"],
        "value_creation": value_creation(res.base, a),
        "merger": {**c["merger"], "stock_pct": c["merger_assumptions"].stock_pct,
                   "synergies": c["merger_assumptions"].synergies, "debt_rate": c["merger_assumptions"].debt_rate,
                   "acquirer_price": c["acquirer"].price, "acquirer_shares": c["acquirer"].shares},
        "merger_grid": {"stock_pct": list(c["merger_assumptions"].grid_stock_pct),
                        "synergies": list(c["merger_assumptions"].grid_synergies), "accretion": c["merger_grid"]},
        "sensitivities": {"irr_cash_comp_plus_1pt": c["irr_cc_up"] - res.base.irr,
                          "irr_exit_plus_step": (c["irr_exit_up"] - res.base.irr) if c["irr_exit_up"] is not None
                          else None, "exit_step": c["exit_step"]},
        "verification": None if report is None else {
            "engine": engine, "cells_compared": report.compared, "mismatches": len(report.mismatches),
            "checks_total": report.checks_total, "irr_4dp": report.irr_4dp, "ok": report.ok},
    }


def _summary_md(f: dict) -> str:
    m, tr, tg = f["meta"], f["transaction"], f["target"]
    lines = [f"# {m['target']} ({m['ticker']}): build summary", ""]
    if m["synthetic"]:
        lines += [f"**{m['note']}**", ""]
    lines += [f"Snapshot as of {m['snapshot_as_of']}; LTM to {m['ltm_end']}; prices as of {m['price_as_of']}.", "",
              "| Item | Value |", "|---|---|",
              f"| LTM revenue | ${tg['revenue']:,.0f}m |",
              f"| Revenue growth | {tg['growth']:.1%} |" if tg["growth"] is not None else "| Revenue growth | n.a. |",
              f"| Adj. EBITDA margin (incl. SBC add-back) | {tg['adj_margin']:.1%} |",
              f"| PF EBITDA margin (after cash comp) | {tg['pf_margin']:.1%} |",
              f"| SBC % of revenue | {tg['sbc_pct']:.1%} |",
              f"| Offer price (premium) | ${tr['offer']:,.2f} ({tr['premium']:.0%}) |",
              f"| Enterprise value | ${tr['ev']:,.0f}m |",
              f"| EV / LTM revenue; adj. EBITDA; PF EBITDA | {tr['ev_revenue']:.1f}x; {tr['ev_adj_ebitda']:.1f}x; "
              f"{tr['entry_pf_multiple']:.1f}x |",
              f"| Debt at close (x PF EBITDA) | ${tr['tlb'] + tr['notes']:,.0f}m ({tr['lev_close']:.1f}x) |",
              f"| Sponsor equity (% of sources) | ${tr['equity']:,.0f}m ({tr['equity_pct']:.0%}) |"]
    for k, cf in f["cases"].items():
        lines.append(f"| {cf['label']}: IRR / MOIC / min headroom | {cf['irr']:.1%} / {cf['moic']:.2f}x / "
                     f"{cf['min_headroom']:.0%} (breach years: {cf['breach_years'] or 'none'}) |")
    bp = f.get("breach_point")
    lines.append(f"| Downside depth that first breaches the covenant | "
                 + (f"{bp['scale']:.2f}x the downside's shortfall to base (year {bp['breach_year']}, PF margin "
                    f"{bp['pf_margin']:.1%}) |" if bp else "no breach up to 5x |"))
    af = f["affordability"]
    lines += [f"| Price for {af['irr_low']:.0%} / {af['irr_high']:.0%} IRR | ${af['price_at_low']:,.2f} / "
              f"${af['price_at_high']:,.2f} |"]
    cm, pr = f["comps"], f["precedents"]
    if cm.get("median"):
        lines.append(f"| Comps median EV / revenue; EV / adj. EBITDA (n={cm['n']}) | "
                     f"{cm['median']['ev_revenue']:.1f}x; {cm['median']['ev_adj_ebitda']:.1f}x |")
    hc = pr.get("headline_check") or {}
    if hc.get("all_deals", {}).get("median") is not None:
        lines.append(f"| Precedents median EV / revenue at announced values, all {hc['all_deals']['n']} deals | "
                     f"{hc['all_deals']['median']:.1f}x (the {len(pr['excluded'])} unreconciled: "
                     f"{hc['excluded_deals']['median']:.1f}x) |" if hc.get("excluded_deals", {}).get("median") is not None
                     else f"| Precedents median EV / revenue at announced values, all {hc['all_deals']['n']} deals | "
                          f"{hc['all_deals']['median']:.1f}x |")
    if pr.get("median"):
        lines.append(f"| Precedents median EV / revenue; EV / adj. EBITDA (n={pr['n_in_stats']} of {pr['n']}) | "
                     f"{pr['median']['ev_revenue']:.1f}x; {pr['median']['ev_adj_ebitda']:.1f}x |")
    if pr["premium"]["median"] is not None:
        lines.append(f"| Precedent median stated premium (n={pr['premium']['n']}) | {pr['premium']['median']:.0%} |")
    mg_ = f["merger"]
    lines += [f"| {m['acquirer']}: accretion at {mg_['stock_pct']:.0%} stock | {mg_['accretion']:+.1%} |",
              f"| Synergies for zero accretion (pre-tax) | ${mg_['breakeven']:,.0f}m |", ""]
    v = f["verification"]
    if v:
        lines += ["## Excel / Python cross-check", "",
                  f"Recalculated with {v['engine']}; {v['cells_compared']} cells compared, {v['mismatches']} "
                  f"mismatches; workbook checks total {v['checks_total']}.", ""]
        for case, (x, p) in v["irr_4dp"].items():
            lines.append(f"- IRR {case}: workbook {x}, Python {p}")
    else:
        lines += ["## Excel / Python cross-check", "", "Not run (no spreadsheet engine).", ""]
    if m["snapshot_problems"]:
        lines += ["", "## Snapshot problems", ""] + [f"- {p}" for p in m["snapshot_problems"]]
    return "\n".join(lines) + "\n"


def run(snap: dict, out_dir: Path, do_recalc: bool = True, engine: str = "auto", make_memo: bool = True,
        config_dir: Path = CONFIG_DIR) -> BuildOutputs:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    c = compute(snap, config_dir)
    t = c["target"]
    meta = {"synthetic": bool(snap.get("manifest", {}).get("synthetic")), "note": snap.get("manifest", {}).get("note"),
            "history": snap["companies"][snap["universe"]["target"]].get("history", {})}
    built = workbook.build(out_dir / WORKBOOK_NAME, t, c["assumptions"], c["merger_assumptions"], c["comps"],
                           c["precedents"], c["acquirer"], meta)
    report, used = None, None
    if do_recalc:
        used = rc.recalc(built.path, engine)
        expected = verify.expected_values(c["results"], c["comps_stats"], c["regression"], c["reg_implied"],
                                          c["prec_stats"], c["football"], c["merger"], c["merger_grid"])
        report = verify.compare(built.path, built.cellmap, expected)
    f = facts_from(c, snap, report, used)
    files = [built.path]
    syn = f["meta"]["synthetic"]
    res = c["results"]
    png = {
        "football": charts.football(c["football"], t.price, res.base.tx.offer_price, out_dir / "football_field.png",
                                    syn),
        "leverage": charts.leverage({k: r.rows["net_leverage"] for k, r in res.cases.items()}, res.covenant,
                                    res.refi.rows["cov_max"][1:], {k: r["label"] for k, r in f["cases"].items()},
                                    out_dir / "leverage_vs_covenant.png", syn),
        "comps": charts.comps_scatter(c["comps"], c["regression"],
                                      (t.ticker, c["growth"], f["target"]["ev_revenue_unaffected"])
                                      if c["growth"] is not None else None, out_dir / "comps_ev_revenue_growth.png",
                                      syn),
    }
    files += list(png.values())
    (out_dir / "facts.json").write_text(json.dumps(f, indent=1, default=str), encoding="utf-8")
    (out_dir / "summary.md").write_text(_summary_md(f), encoding="utf-8")
    files += [out_dir / "facts.json", out_dir / "summary.md"]
    if make_memo:
        files.append(memo.build(f, png, out_dir / "ic_memo.pdf"))
    return BuildOutputs(out_dir, built.path, f, report, used, files, built.cellmap)
