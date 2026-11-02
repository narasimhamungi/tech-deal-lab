"""Six-page investment committee memo (PDF, A4 landscape), written from the
build facts. Each page states its conclusion in the headline and shows the
numbers behind it; the wording changes with the results (a deal that clears
the hurdle reads differently from one that does not).
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Frame, Image, KeepInFrame, Paragraph, Spacer, Table, TableStyle

W, H = landscape(A4)
MARGIN = 14 * mm
NAVY = colors.HexColor("#1F3864")
INK = colors.HexColor("#0b0b0b")
INK2 = colors.HexColor("#52514e")
RULE = colors.HexColor("#bfbfbf")
SHADE_1 = colors.HexColor("#cde2fb")   # sequential blue, step 100
SHADE_2 = colors.HexColor("#86b6ef")   # step 250
RED = colors.HexColor("#c00000")

STYLES = {
    "headline": ParagraphStyle("headline", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=INK),
    "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=10.5, leading=13, textColor=INK, spaceBefore=6,
                        spaceAfter=4),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=13.5, textColor=INK, alignment=TA_LEFT),
    "bullet": ParagraphStyle("bullet", fontName="Helvetica", fontSize=10, leading=13.5, textColor=INK, leftIndent=10,
                             bulletIndent=0, spaceAfter=5),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=10.5, textColor=INK2, spaceBefore=3),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=10, textColor=INK),
}


def pct(x, d=1, sign=False):
    if x is None:
        return "n.a."
    return f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"


def article(x) -> str:
    """'a' or 'an' before a percentage written as digits (an 8%, an 11%, a 30%)."""
    n = str(round(abs(x) * 100)) if x is not None else ""
    return "an" if n.startswith("8") or n in ("11", "18") else "a"


def pts(x, d=1):
    """An IRR difference in percentage points, without a sign."""
    return "n.a." if x is None else f"{abs(x) * 100:.{d}f} points"


def mult(x, d=1):
    return "n.a." if x is None else f"{x:.{d}f}x"


def money(x, d=0):
    return "n.a." if x is None else f"{x:,.{d}f}"


def price(x):
    return "n.a." if x is None else f"${x:,.2f}"


def P(text, style="body"):
    return Paragraph(text, STYLES[style])


def bullets(items):
    return [Paragraph(t, STYLES["bullet"], bulletText="-") for t in items]


def table(rows, widths, header=True, bold_rows=(), shade=None, first_col_left=True, font=9):
    t = Table(rows, colWidths=widths, hAlign="LEFT")
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", font),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT" if first_col_left else "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, RULE),
    ]
    if header:
        style += [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", font), ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK)]
    for r in bold_rows:
        style.append(("FONT", (0, r), (-1, r), "Helvetica-Bold", font))
    for cell, color in (shade or []):
        style.append(("BACKGROUND", cell, cell, color))
    t.setStyle(TableStyle(style))
    return t


def fit(widths, avail):
    """Scale column widths down so the table fits the frame."""
    total = sum(widths)
    k = min(1.0, (avail - 2) / total)
    return [w * k for w in widths]


def _hurdle_shade(v, lo, hi):
    if v is None or isinstance(v, str):
        return None
    if v >= hi:
        return SHADE_2
    if v >= lo:
        return SHADE_1
    return None


class Memo:
    def __init__(self, f: dict, charts: dict[str, Path], path: Path):
        self.f, self.charts, self.path = f, charts, Path(path)
        self.c = canvas.Canvas(str(self.path), pagesize=(W, H))
        m = f["meta"]
        self.c.setTitle(f"IC memo: {m['target']} take-private")
        self.c.setAuthor("Tech Deal Lab")
        self.page = 0

    # ---------------------------------------------------------------- frame
    @staticmethod
    def split(left_w: float) -> tuple[float, float]:
        avail_w = W - 2 * MARGIN - 18
        return avail_w * left_w, avail_w - avail_w * left_w

    def slide(self, title: str, headline: str, left: list, right: list, left_w: float = 0.56):
        c, m = self.c, self.f["meta"]
        self.page += 1
        c.setFillColor(NAVY)
        c.rect(0, H - 34, W, 34, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(MARGIN, H - 22, title)
        c.setFont("Helvetica", 8.5)
        c.drawRightString(W - MARGIN, H - 22, f"{m['target']} ({m['ticker']}) | Investment committee memo")
        top = H - 40
        head = Frame(MARGIN, top - 46, W - 2 * MARGIN, 46, showBoundary=0, leftPadding=0, rightPadding=0,
                     topPadding=4, bottomPadding=0)
        head.addFromList([KeepInFrame(W - 2 * MARGIN, 42, [P(headline, "headline")], mode="shrink")], c)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
        c.line(MARGIN, top - 50, W - MARGIN, top - 50)
        body_top, body_bottom = top - 56, 40
        avail_w = W - 2 * MARGIN - 18
        lw = avail_w * left_w
        rw = avail_w - lw
        for x, w, content in ((MARGIN, lw, left), (MARGIN + lw + 18, rw, right)):
            fr = Frame(x, body_bottom, w, body_top - body_bottom, showBoundary=0, leftPadding=0, rightPadding=0,
                       topPadding=0, bottomPadding=0)
            fr.addFromList([KeepInFrame(w, body_top - body_bottom, content, mode="shrink")], c)
        c.setStrokeColor(RULE)
        c.line(MARGIN, 30, W - MARGIN, 30)
        c.setFillColor(INK2)
        c.setFont("Helvetica", 7)
        if m["synthetic"]:
            source = "Source: synthetic snapshot (invented companies and deals, for testing). Model and checks: " \
                     "tech_deal_lab.xlsx."
        else:
            source = (f"Sources: SEC EDGAR XBRL company facts (LTM to {m['ltm_end']}); share prices as of "
                      f"{m['price_as_of']}; precedent terms from the announcements cited in the workbook. "
                      "Model and checks: tech_deal_lab.xlsx.")
        c.drawString(MARGIN, 19, source)
        c.drawRightString(W - MARGIN, 19, f"{self.page}")
        if m["synthetic"]:
            c.setFillColor(RED)
            c.setFont("Helvetica-Bold", 8)
            c.drawString(MARGIN, 8, "SYNTHETIC DATA: " + (m.get("note") or ""))
        c.showPage()

    def img(self, key: str, width: float):
        path = self.charts.get(key)
        if not path or not Path(path).exists():
            return Spacer(1, 1)
        from reportlab.lib.utils import ImageReader
        iw, ih = ImageReader(str(path)).getSize()
        return Image(str(path), width=width, height=width * ih / iw)

    # ---------------------------------------------------------------- pages
    def p1_recommendation(self):
        f = self.f
        lw, rw = self.split(0.47)
        tr, af, cases, tg = f["transaction"], f["affordability"], f["cases"], f["target"]
        base, down, refi = cases["base"], cases["downside"], cases["refi"]
        lo = af["irr_low"]
        if base["irr"] >= lo:
            head = (f"Proceed at {price(tr['offer'])}: the base case returns {pct(base['irr'])} "
                    f"({mult(base['moic'], 2)}) over five years, above the {pct(lo, 0)} hurdle.")
        elif af["price_at_low"] > tg["price"]:
            head = (f"Do not proceed at {price(tr['offer'])}: the base case returns {pct(base['irr'])} "
                    f"({mult(base['moic'], 2)}), short of the {pct(lo, 0)} hurdle. A {pct(lo, 0)} return supports "
                    f"{price(af['price_at_low'])} a share, {article(af['premium_at_low'])} {pct(af['premium_at_low'], 0)} premium.")
        else:
            head = (f"Do not proceed: at {price(tr['offer'])} the base case returns {pct(base['irr'])}, and no "
                    f"premium to the {price(tg['price'])} unaffected price earns {pct(lo, 0)} on these assumptions.")
        left = [
            P("Transaction", "h"),
            table([["Unaffected share price", price(tg["price"])],
                   [f"Offer price ({pct(tr['premium'], 0)} premium)", price(tr["offer"])],
                   ["Equity purchase price ($m)", money(tr["equity_purchase"])],
                   ["Enterprise value ($m)", money(tr["ev"])],
                   ["EV / LTM revenue", mult(tr["ev_revenue"])],
                   ["EV / LTM adj. EBITDA", mult(tr["ev_adj_ebitda"])],
                   ["EV / LTM PF EBITDA (entry; exit held flat)", mult(tr["entry_pf_multiple"])],
                   ["Debt at close ($m; x PF EBITDA)", f"{money(tr['tlb'] + tr['notes'])}; {mult(tr['lev_close'])}"],
                   ["Sponsor equity ($m; % of sources)", f"{money(tr['equity'])}; {pct(tr['equity_pct'], 0)}"]],
                  fit([230, 110], lw), header=False),
            Spacer(1, 6),
            P("Returns by case", "h"),
            table([["Case", "IRR", "MOIC", "Peak lev.", "Headroom", "Breaches"]] +
                  [[cf["label"], pct(cf["irr"]), mult(cf["moic"], 2), mult(cf["peak_net_leverage"], 2),
                    pct(cf["min_headroom"], 0), ", ".join(f"Y{y}" for y in cf["breach_years"]) or "none"]
                   for cf in (base, down, refi)], fit([128, 48, 46, 54, 56, 56], lw)),
            P("Peak lev. = highest net debt / PF EBITDA; headroom = lowest EBITDA cushion to the covenant; breaches "
              "= years tested above the covenant.", "small"),
        ]
        sens = f["sensitivities"]
        repaid = base["debt_repaid"]
        drivers = [
            f"<b>Price.</b> Entry at {mult(tr['entry_pf_multiple'])} PF EBITDA ({mult(tr['ev_adj_ebitda'])} adj. "
            f"EBITDA); the exit is held at the same multiple, so returns come from EBITDA growth and debt paydown "
            "alone.",
            f"<b>Stock comp.</b> SBC is {pct(tg['sbc_pct'], 0)} of revenue. Replacing {pct(tr['cc_pct'], 0)} of revenue "
            f"with cash takes the margin from {pct(tg['adj_margin'], 0)} (adj.) to {pct(tg['pf_margin'], 0)} (PF); each "
            f"further point of revenue in cash comp {'reduces' if sens['irr_cash_comp_plus_1pt'] < 0 else 'raises'} "
            f"IRR by {pts(sens['irr_cash_comp_plus_1pt'])}.",
            f"<b>Deleveraging.</b> Base-case free cash flow repays {money(repaid)}m of debt; net leverage goes from "
            f"{mult(base['rows']['net_leverage'][0])} at close to {mult(base['rows']['net_leverage'][-1])} in year 5.",
        ]
        if sens.get("irr_exit_plus_step") is not None:
            drivers.append(f"<b>Exit.</b> Each {mult(sens['exit_step'])} on the exit multiple is worth "
                           f"{pts(sens['irr_exit_plus_step'])} of IRR.")
        if down["breach_years"]:
            drivers.append(f"<b>Downside.</b> The covenant is breached in year {down['breach_years'][0]}; the "
                           f"amendment that cures it costs a further {pts(refi['irr'] - down['irr'])} of IRR.")
        else:
            bp0 = f.get("breach_point")
            drivers.append(f"<b>Downside.</b> The covenant holds; headroom bottoms at {pct(down['min_headroom'], 0)} in "
                           f"year {down['min_headroom_year']}"
                           + (f"; it breaks at {bp0['scale']:.1f}x the downside's shortfall." if bp0 else "."))
        vc = f["value_creation"]
        bridge = [["Base case, $m", "$m", "% of gain"]]
        for label, key in (("EBITDA growth at the entry multiple", "ebitda_growth"),
                           ("Change in exit multiple", "multiple"), ("Net debt reduction", "deleveraging"),
                           ("Transaction fees", "fees"), ("Management incentive", "mip")):
            bridge.append([label, money(vc[key]), pct(vc[key] / vc["gain"], 0) if vc["gain"] else "n.a."])
        bridge.append(["Sponsor equity gain", money(vc["gain"]), ""])
        right = [P("What decides the answer", "h")] + bullets(drivers) + [
            Spacer(1, 4), P("Where the equity gain comes from", "h"),
            table(bridge, fit([190, 60, 60], rw), bold_rows=(len(bridge) - 1,))]
        self.slide("1. Recommendation", head, left, right, 0.47)

    def p2_profile(self):
        f = self.f
        lw, rw = self.split(0.55)
        tg, cm = f["target"], f["comps"]
        med, p25, p75 = cm.get("median", {}), cm.get("p25", {}), cm.get("p75", {})
        r40 = tg["rule_of_40"]
        head = (f"{f['meta']['target']}: {pct(tg['growth'], 1)} revenue growth, {pct(tg['adj_margin'], 0)} adj. EBITDA "
                f"margin and {pct(tg['fcf_margin'], 0)} FCF margin. Rule of 40 at {money(r40)} against a comps median of "
                f"{money(med.get('rule_of_40'))}.")
        rows = [["LTM", f["meta"]["ticker"], "Comps 25th", "Median", "75th"]]
        for label, key, val, fmt in (
                ("Revenue growth", "revenue_growth", tg["growth"], pct),
                ("Adj. EBITDA margin", "adj_ebitda_margin", tg["adj_margin"], pct),
                ("FCF margin", "fcf_margin", tg["fcf_margin"], pct),
                ("SBC % of revenue", "sbc_pct_revenue", tg["sbc_pct"], pct),
                ("Rule of 40", "rule_of_40", r40, lambda v: money(v)),
                ("EV / revenue (unaffected)", "ev_revenue", tg["ev_revenue_unaffected"], mult),
                ("EV / adj. EBITDA (unaffected)", "ev_adj_ebitda", tg["ev_adj_unaffected"], mult)):
            rows.append([label, fmt(val), fmt(p25.get(key)), fmt(med.get(key)), fmt(p75.get(key))])
        left = [P(f"Against {cm['n']} trading comparables", "h"), table(rows, fit([150, 62, 62, 62, 62], lw)),
                Spacer(1, 4),
                P(f"Comparables: {', '.join(cm['tickers'])}. Adj. EBITDA = operating income + D&A + stock comp. FCF = "
                  "cash from operations - capex - capitalised software.", "small")]
        hist = f.get("history") or {}
        if hist:
            years = sorted(hist)[-3:]
            hrows = [["$m"] + [f"FY {dt.date.fromisoformat(y):%b %Y}" for y in years] + ["LTM"]]
            for label, key in (("Revenue", "revenue"), ("Operating income", "operating_income"),
                               ("Stock comp", "sbc"), ("Cash from operations", "cfo")):
                hrows.append([label] + [money(hist[y].get(key)) for y in years] + [money(tg.get(key))])
            left += [Spacer(1, 8), P("Fiscal-year history (10-K)", "h"), table(hrows, fit([120] + [72] * (len(years) + 1), lw))]
        reg = cm.get("regression") or {}
        note = ""
        if reg.get("slope") is not None and cm.get("reg_implied_ev_revenue") is not None:
            note = (f"Across the comps, EV / revenue rises {reg['slope']:.2f}x per point of growth "
                    f"(R-squared {reg['r2']:.2f}); at its growth the target would trade at "
                    f"{mult(cm['reg_implied_ev_revenue'])} against {mult(tg['ev_revenue_unaffected'])} today.")
        right = [P("Growth is what the market pays for", "h"), self.img("comps", rw), P(note, "small")]
        self.slide("2. Business and financial profile", head, left, right, 0.55)

    def p3_valuation(self):
        f = self.f
        lw, rw = self.split(0.6)
        tr, fb, pr = f["transaction"], f["football"], f["precedents"]
        cm = f["comps"]
        med_c = (cm.get("median") or {}).get("ev_revenue")
        med_p = (pr.get("median") or {}).get("ev_revenue")
        prem = pr["premium"]
        head = (f"The {price(tr['offer'])} offer is {mult(tr['ev_revenue'])} LTM revenue, against medians of "
                f"{mult(med_c)} for trading comps and {mult(med_p)} for precedents; the {pct(tr['premium'], 0)} "
                f"premium compares with a {pct(prem['median'], 0)} median stated premium.")
        rows = [["$ per share", "Low", "High"]]
        for r in fb:
            rows.append([r["method"], price(r["low"]), price(r["high"])])
        rows.append(["Offer price", price(tr["offer"]), ""])
        right = [P("Valuation ranges", "h"), table(rows, fit([170, 58, 58], rw), bold_rows=(len(rows) - 1,)),
                 Spacer(1, 6),
                 P(f"Multiple ranges are 25th-75th percentiles. Precedents: {pr['n_in_stats']} of {pr['n']} deals pass "
                   "the reconciliation of implied value to the announced headline (within 10%); the others are shown "
                   "in the workbook but kept out of the statistics. Precedent financials come from each target's "
                   "filings before the announcement date; no Capital IQ or Mergermarket data.", "small")]
        hc = pr.get("headline_check") or {}
        if hc.get("excluded_all_below") and hc.get("all_deals", {}).get("median") is not None:
            right.append(P(f"<b>The exclusion is not neutral.</b> Every unreconciled deal's implied value is below its "
                           f"announced value ({pct(-hc['excluded_gap_max'], 0)} to {pct(-hc['excluded_gap_min'], 0)}), "
                           "the pattern of a share count that misses options, RSUs or convertibles at the offer price. "
                           f"At announced values the median EV / revenue of all {hc['all_deals']['n']} deals is "
                           f"{mult(hc['all_deals']['median'])}, against {mult(med_p)} for the reconciled "
                           f"{pr['n_in_stats']}.", "small"))
        left = [self.img("football", lw)]
        self.slide("3. Valuation", head, left, right, 0.6)

    def p4_lbo(self):
        f = self.f
        lw, rw = self.split(0.47)
        tr, g, base, af = f["transaction"], f["grid"], f["cases"]["base"], f["affordability"]
        debt = tr["tlb"] + tr["notes"]
        head = (f"{money(debt)}m of debt ({mult(tr['lev_close'])} PF EBITDA) and {money(tr['equity'])}m of sponsor "
                f"equity ({pct(tr['equity_pct'], 0)} of sources). Base case: {pct(base['irr'])} IRR, "
                f"{mult(base['moic'], 2)} MOIC; {pct(af['irr_low'], 0)} needs a price of {price(af['price_at_low'])}.")
        su = [["Sources", "$m", "Uses", "$m"],
              ["Term loan B", money(tr["tlb"]), "Purchase of equity", money(tr["equity_purchase"])],
              ["Senior notes", money(tr["notes"]), "Refinance existing debt", money(tr["existing_debt"])],
              ["Existing cash used", money(tr["cash_used"]), "Advisory and deal fees", money(tr["adv_fee"])],
              ["Sponsor equity", money(tr["equity"]), "Financing fees", money(tr["fin_fee"])],
              ["Total", money(tr["uses"]), "Total", money(tr["uses"])]]
        su_t = table(su, fit([92, 52, 110, 52], lw), bold_rows=(5,))
        terms = [["Tranche", "x PF EBITDA", "Pricing"],
                 ["Revolver (undrawn)", money(tr["revolver_commitment"]) + "m", f"base + {pct(tr['rev_spread'], 2)}"],
                 ["Term loan B", mult(tr["tlb_multiple"], 2), f"base + {pct(tr['tlb_spread'], 2)}; 1% amort.; "
                                                               f"{pct(tr['sweep_pct'], 0)} sweep"],
                 ["Senior notes", mult(tr["notes_multiple"], 2), f"{pct(tr['notes_coupon'], 2)} fixed"]]
        terms_t = table(terms, fit([92, 62, 152], lw))
        terms_t.setStyle(TableStyle([("ALIGN", (2, 0), (2, -1), "LEFT"), ("LEFTPADDING", (2, 0), (2, -1), 12)]))
        left = [P("Sources and uses ($m)", "h"), su_t, Spacer(1, 6), P("Debt terms", "h"), terms_t,
                P(f"Base rate {pct(tr['base_rate'], 2)} (assumption). Interest on opening balances. Management "
                  f"incentive: {pct(tr['mip_pct'], 0)} of the equity gain at exit.", "small")]
        lo, hi = af["irr_low"], af["irr_high"]
        grid = [["Entry \\ exit"] + [mult(x) for x in g["exit"]]]
        shade = []
        for j, (em, row) in enumerate(zip(g["entry"], g["irr"])):
            grid.append([f"{mult(em)} ({price(g['prices'][j])})"] + [pct(v) if v is not None else "n.m." for v in row])
            for i, v in enumerate(row):
                s = _hurdle_shade(v, lo, hi)
                if s is not None:
                    shade.append(((i + 1, j + 1), s))
        mid = len(g["entry"]) // 2
        grid_t = table(grid, fit([92] + [44] * len(g["exit"]), rw), shade=shade, bold_rows=(mid + 1,))
        lev = [["TLB (x)", "Total debt (x)", "Equity ($m)", "IRR", "Y1 coverage"]]
        for row in f["leverage"]:
            lev.append([mult(row["tlb_multiple"], 2), mult(row["lev_close"], 2), money(row["equity"]), pct(row["irr"]),
                        mult(row["coverage_y1"]) if row["coverage_y1"] is not None else "n.m."])
        right = [P("IRR by entry and exit multiple (x PF EBITDA; offer per share)", "h"), grid_t,
                 P(f"Shading: light = at least {pct(lo, 0)}, dark = at least {pct(hi, 0)}.", "small"), Spacer(1, 6),
                 P("IRR by term loan size (base exit multiple)", "h"), table(lev, fit([62, 62, 62, 50, 58], rw)),
                 P(f"Price for a {pct(hi, 0)} / {pct(lo, 0)} IRR: {price(af['price_at_high'])} / "
                   f"{price(af['price_at_low'])} a share.", "small")]
        self.slide("4. LBO structure and returns", head, left, right, 0.47)

    def p5_downside(self):
        f = self.f
        lw, rw = self.split(0.55)
        cases, rf = f["cases"], f["refi"]
        base, down, refi = cases["base"], cases["downside"], cases["refi"]
        cost = refi["irr"] - down["irr"]
        if down["breach_years"]:
            y = down["breach_years"][0]
            head = (f"The downside breaches the covenant in year {y} (net leverage "
                    f"{mult(down['rows']['net_leverage'][y], 2)} against {mult(down['rows']['cov_max'][y], 2)}). An "
                    f"amendment at the start of year {rf['year']} keeps the company in compliance at a cost of "
                    f"{pts(cost)} of IRR.")
        else:
            bp = f.get("breach_point")
            depth = (f" It breaks if the downside is {bp['scale']:.1f}x as deep (year {bp['breach_year']}, PF margin "
                     f"{pct(bp['pf_margin'])})." if bp else " It does not break even at five times the downside.")
            head = (f"The covenant holds in the downside: headroom bottoms at {pct(down['min_headroom'], 0)} in year "
                    f"{down['min_headroom_year']}, and the downside IRR is {pct(down['irr'])}.{depth} An amendment "
                    f"in year {rf['year']}, which this downside does not need, would cost a further {pts(cost)} of IRR.")
        years = list(range(1, len(base["rows"]["revenue"])))
        rows = [["", *[f"Y{y}" for y in years]]]
        for label, key, case, fmt in (
                ("PF EBITDA, base ($m)", "pf_ebitda", base, money),
                ("PF EBITDA, downside ($m)", "pf_ebitda", down, money),
                ("Net leverage, base", "net_leverage", base, lambda v: mult(v, 2)),
                ("Net leverage, downside", "net_leverage", down, lambda v: mult(v, 2)),
                ("Covenant maximum", "cov_max", down, lambda v: mult(v, 2)),
                ("Headroom, downside", "headroom", down, lambda v: pct(v, 0)),
                ("Net leverage, amendment case", "net_leverage", refi, lambda v: mult(v, 2)),
                ("Covenant after amendment", "cov_max", refi, lambda v: mult(v, 2)),
                ("Headroom, amendment case", "headroom", refi, lambda v: pct(v, 0)),
                ("Liquidity, downside ($m)", "liquidity", down, money)):
            rows.append([label] + [fmt(case["rows"][key][y]) for y in years])
        right = [P("Downside path by year", "h"), table(rows, fit([128] + [38] * len(years), rw)), Spacer(1, 6),
                 P(f"Downside: growth falls to 0-3% and the adj. EBITDA margin drops up to 5 points below LTM before "
                   f"recovering. Amendment case: same operations; from year {rf['year']} the term loan margin steps up "
                   f"{pct(rf['step_up'], 2)}, a {pct(rf['fee_pct'], 1)} fee is paid on the term loan and the covenant "
                   f"is reset {mult(rf['reset'], 2)} looser. Covenant: maximum net debt / PF EBITDA, opening with a "
                   f"30% EBITDA cushion to closing leverage and stepping down each year.", "small")]
        left = [self.img("leverage", lw)]
        self.slide("5. Downside, covenant and refinancing", head, left, right, 0.55)

    def p6_strategic(self):
        f = self.f
        lw, rw = self.split(0.52)
        mg, mgg, meta, tr = f["merger"], f["merger_grid"], f["meta"], f["transaction"]
        word = "accretive" if mg["accretion"] >= 0 else "dilutive"
        head = (f"For {meta['acquirer']}, buying at {price(tr['offer'])} with {pct(mg['stock_pct'], 0)} stock is "
                f"{pct(abs(mg['accretion']), 1)} {word} to normalised EPS with {money(mg['synergies'])}m of synergies; "
                f"{money(mg['breakeven'])}m of pre-tax synergies breaks even.")
        rows = [["Equity purchase price ($m)", money(mg["value"])],
                [f"New {meta['acquirer_ticker']} shares issued (m)", money(mg["new_shares"], 1)],
                ["New debt for the cash portion ($m)", money(mg["cash"])],
                ["Acquirer standalone EPS ($)", f"{mg['eps_sa']:.2f}"],
                ["Pro forma EPS ($)", f"{mg['pf_eps']:.2f}"],
                ["Accretion / (dilution)", pct(mg["accretion"], 1, True)],
                ["Pre-tax synergies for zero accretion ($m)", money(mg["breakeven"])],
                [f"{meta['acquirer_ticker']} holders' share of the combined company", pct(mg["ownership"], 1)]]
        grid = [["Stock \\ synergies ($m)"] + [money(s) for s in mgg["synergies"]]]
        for s, row in zip(mgg["stock_pct"], mgg["accretion"]):
            grid.append([pct(s, 0)] + [pct(v, 1, True) for v in row])
        left = [P("Merger consequences", "h"), table(rows, fit([230, 80], lw), header=False), Spacer(1, 6),
                P("Accretion / (dilution) by stock consideration and synergies", "h"),
                table(grid, fit([110] + [50] * len(mgg["synergies"]), lw)),
                P("EPS basis: LTM pre-tax income at one normalised tax rate for both companies, so one-off tax items "
                  "do not drive the result. Intangibles amortised; full run-rate synergies in year 1.", "small")]
        cases, sens = f["cases"], f["sensitivities"]
        pr = f["precedents"]
        qs = [
            f"<b>Retention cost.</b> The model replaces {pct(tr['cc_pct'], 0)} of revenue of stock comp with cash. "
            f"Diligence: the actual retention plan; each extra point of revenue costs "
            f"{pts(sens['irr_cash_comp_plus_1pt'])} of IRR.",
            f"<b>Growth durability.</b> Downside growth of 0-3% takes IRR to {pct(cases['downside']['irr'])}. "
            "Diligence: net revenue retention, seat compression, renewal cohorts.",
            "<b>Cost base.</b> The base case adds margin each year. Diligence: the cost programme behind it, by "
            "function, and its one-off costs.",
            "<b>Exit.</b> The exit is at the entry multiple. Diligence: who buys a business of this size and "
            "growth in five years, and at what multiple.",
            f"<b>Data limits.</b> Comps and precedents are built from SEC XBRL filings (LTM, point in time for "
            f"precedents); {len(pr['excluded'])} of {pr['n']} precedents failed the headline reconciliation. No "
            "management case, no quality-of-earnings work.",
        ]
        right = [P("Diligence questions that would change the answer", "h")] + bullets(qs)
        self.slide("6. Strategic alternative and diligence", head, left, right, 0.52)

    def build(self) -> Path:
        self.p1_recommendation()
        self.p2_profile()
        self.p3_valuation()
        self.p4_lbo()
        self.p5_downside()
        self.p6_strategic()
        self.c.save()
        return self.path


def build(facts: dict, charts: dict[str, Path], path: Path) -> Path:
    return Memo(facts, charts, path).build()
