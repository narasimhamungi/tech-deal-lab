"""Build the one-page overview (docs/overview.pdf, docs/overview.png) from outputs/facts.json.

Every number on the page comes from facts.json, which `techdeal build` writes. Run that first.
"""

from __future__ import annotations

import json
from pathlib import Path

from _page import AXIS, BAD, BLUE, INK2, M, ORANGE, W, Page

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "github.com/narasimhamungi/docusign-lbo"


def main() -> None:
    f = json.loads((ROOT / "outputs" / "facts.json").read_text())
    if f["meta"]["synthetic"]:
        raise SystemExit("facts.json is from the synthetic snapshot; run `techdeal build` on the real one")
    t, tx, base, down = f["target"], f["transaction"], f["cases"]["base"], f["cases"]["downside"]
    aff, ver, vc, mg = f["affordability"], f["verification"], f["value_creation"], f["merger"]
    pre, comps = f["precedents"], f["comps"]
    hurdle = aff["irr_low"]

    p = Page("DocuSign take-private LBO",
             f"A hypothetical sponsor buyout of {f['meta']['ticker']} at a {tx['premium']:.0%} premium "
             f"(${tx['offer']:.2f} a share against ${t['price']:.2f} on {f['meta']['price_as_of']}), with "
             f"{f['meta']['acquirer']} as the strategic alternative. No bid exists; the subject and buyer are "
             f"set in config/universe.yml.")
    y = p.flow(["SEC filings\nand prices", f"{comps['n']} trading comps\n{pre['n']} precedents",
                "Excel LBO\nbase, downside,\namendment", "Python replica\nmust match\nthe workbook",
                "Merger case\nfor a strategic\nbuyer", "Investment\ncommittee memo"], 32)
    y = p.tiles([(f"{base['irr']:.1%}", f"base-case IRR ({base['moic']:.2f}x)\nagainst a {hurdle:.0%} hurdle"),
                 (f"${aff['price_at_low']:.2f}", f"price a {hurdle:.0%} return supports\n(offer ${tx['offer']:.2f})"),
                 (f"{t['sbc_pct']:.1%}", "of revenue paid in stock,\nwhich changes the real multiple"),
                 (f"{ver['mismatches']} of {ver['cells_compared']:,}", "cells differ between the\nExcel model and Python")],
                y + 5)

    # football field
    ax = p.chart(M + 52, y + 13, W - 2 * M - 52, 50, "Value per share by method ($)", grid="x")
    rows = f["football"][::-1]
    cap = 260
    for i, r in enumerate(rows):
        hi = min(r["high"], cap)
        ax.barh(i, hi - r["low"], left=r["low"], height=0.5, color=BLUE)
        lab = f"{r['low']:.0f}-{r['high']:.0f}"
        ax.text(hi + 3, i, lab + ("  (off scale)" if r["high"] > cap else ""), va="center", fontsize=6.2,
                color=INK2)
    ax.axvline(tx["offer"], color=ORANGE, lw=1.2)
    ax.axvline(t["price"], color=AXIS, lw=1.0, ls="--")
    ax.text(tx["offer"] + 2, len(rows) - 0.35, f"offer ${tx['offer']:.0f}", color=INK2, fontsize=6.2)
    ax.text(t["price"] - 2, len(rows) - 0.35, f"unaffected ${t['price']:.0f}", color=INK2, fontsize=6.2, ha="right")
    ax.set_yticks(range(len(rows)), [r["method"].replace("Trading comps: ", "Comps: ") for r in rows], fontsize=6.4)
    ax.set_xlim(0, cap + 40)
    ax.set_ylim(-0.6, len(rows) + 0.2)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    y2 = y + 13 + 50 + 14

    # leverage vs covenant
    a2 = p.chart(M + 8, y2, 80, 42, "Net leverage against the covenant (x EBITDA)")
    yrs = list(range(len(base["rows"]["net_leverage"])))
    cov = base["rows"]["cov_max"]
    a2.step([i for i in yrs if cov[i]], [c for c in cov if c], where="mid", color=BAD, lw=1.2)
    a2.plot(yrs, base["rows"]["net_leverage"], color=BLUE, lw=2, marker="o", ms=3)
    a2.plot(yrs, down["rows"]["net_leverage"], color=ORANGE, lw=2, marker="o", ms=3)
    a2.text(5.1, cov[-1], "covenant", color=INK2, fontsize=6.2, va="center")
    a2.text(5.1, base["rows"]["net_leverage"][-1], "base", color=INK2, fontsize=6.2, va="center")
    a2.text(5.1, down["rows"]["net_leverage"][-1], "downside", color=INK2, fontsize=6.2, va="center")
    a2.set_xticks(yrs, ["close"] + [f"Y{i}" for i in yrs[1:]])
    a2.set_ylim(0, 9)
    a2.set_xlim(-0.3, 6.2)

    # where the equity gain comes from
    a3 = p.chart(118, y2, W - M - 118, 42, "Where the sponsor's gain comes from ($bn)")
    parts = [("EBITDA\ngrowth", vc["ebitda_growth"]), ("Multiple", vc["multiple"]), ("Debt\npaydown", vc["deleveraging"]),
             ("Fees", vc["fees"]), ("Mgmt\nincentive", vc["mip"])]
    run = 0
    for i, (lab, v) in enumerate(parts):
        a3.bar(i, v / 1e3, bottom=run / 1e3, color=BLUE if v >= 0 else ORANGE, width=0.6)
        a3.text(i, (run + max(v, 0)) / 1e3 + 0.3, f"{v / 1e3:+.1f}", ha="center", fontsize=6.2)
        run += v
    a3.bar(len(parts), vc["gain"] / 1e3, color="#666666", width=0.6)
    a3.text(len(parts), vc["gain"] / 1e3 + 0.3, f"{vc['gain'] / 1e3:.1f}", ha="center", fontsize=6.2)
    a3.set_xticks(range(len(parts) + 1), [x[0] for x in parts] + ["Gain"], fontsize=6.0)
    a3.set_ylim(0, max(vc["ebitda_growth"] + vc["deleveraging"], vc["gain"]) / 1e3 * 1.15)
    y3 = y2 + 42 + 9

    share = {k: vc[k] / vc["gain"] for k in ("ebitda_growth", "deleveraging", "fees", "mip")}
    ex = pre["headline_check"]
    hd = f"{down['min_headroom']:.0%}"
    p.heading("What the model says", M, y3, size=9.5)
    end = p.bullets([
        f"Don't pay ${tx['offer']:.2f}. The base case returns {base['irr']:.1%} ({base['moic']:.2f}x) against a "
        f"{hurdle:.0%} hurdle. A {hurdle:.0%} return supports ${aff['price_at_low']:.2f} (a {aff['premium_at_low']:.0%} "
        f"premium); {aff['irr_high']:.0%} supports ${aff['price_at_high']:.2f}, below the unaffected price.",
        f"Stock comp is {t['sbc_pct']:.1%} of revenue. Paying 5% of revenue in cash instead takes the margin from "
        f"{t['adj_margin']:.1%} to {t['pf_margin']:.1%}, so {tx['ev_adj_ebitda']:.1f}x adjusted EBITDA is "
        f"{tx['entry_pf_multiple']:.1f}x the EBITDA the debt is sized on.",
        f"The return is EBITDA growth: {share['ebitda_growth']:.0%} of the gain at a constant multiple, "
        f"{share['deleveraging']:.0%} from paying down debt, less {-share['fees']:.0%} fees and "
        f"{-share['mip']:.0%} management incentive.",
        f"The downside is a poor return, not a loss: IRR {down['irr']:.1%} ({down['moic']:.2f}x), net leverage peaks "
        f"at {down['peak_net_leverage']:.1f}x and covenant headroom bottoms at {hd} in year {down['min_headroom_year']}. "
        f"The covenant breaks only if the shortfall is {f['breach_point']['scale']:.2f} times as deep.",
        f"Precedents depend on which deals count: {pre['n_in_stats']} of {pre['n']} reconcile to their announced value "
        f"(median {pre['median']['ev_revenue']:.1f}x revenue); the {ex['excluded_deals']['n']} that don't are the richer "
        f"ones (median {ex['excluded_deals']['median']:.1f}x). The offer is {tx['ev_revenue']:.1f}x.",
        f"As a {f['meta']['acquirer'].split(',')[0]} deal, half stock and half cash with ${mg['synergies']}m of "
        f"synergies, it is {-mg['accretion']:.1%} dilutive to EPS; breaking even needs ${mg['breakeven']:,.0f}m.",
    ], y3 + 6.5, width=130, size=7.3)
    p.footer(f"Data: SEC XBRL filings to {f['meta']['ltm_end']}, prices to {f['meta']['price_as_of']} (snapshot "
             f"{f['meta']['snapshot_as_of']}). Operating cases, the covenant, the cash-comp replacement, synergies "
             f"and the base rate are assumptions in config/. Precedent EV/EBITDA is off scale because the targets had "
             f"little EBITDA. Built by scripts/build_overview.py from outputs/facts.json. {REPO_URL}", end)
    p.save(ROOT / "docs")


if __name__ == "__main__":
    main()
