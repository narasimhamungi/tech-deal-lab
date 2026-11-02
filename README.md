# tech-deal-lab

A take-private LBO of a listed B2B software company, built the way a deal team would check it: trading comps and precedent transactions pulled from SEC filings, a formula-driven Excel model with downside, covenant and refinancing cases, an independent Python replica that must agree with the workbook to the cent, merger consequences for a strategic buyer, and a six-page investment committee memo.

The subject is DocuSign (DOCU); the strategic alternative is Salesforce (CRM). Both are set in `config/universe.yml` and can be changed.

## Problem

Software take-privates are priced off two things public data handles badly: adjusted EBITDA that adds back stock-based compensation, and precedent multiples that are usually quoted from paid databases. A sponsor cannot add back stock comp that it will have to replace with cash, and a precedent multiple computed from restated or later numbers flatters the comparison. The question for the model is whether a sponsor can pay a market premium for DocuSign and still earn a 20-25% return once both are handled honestly.

## Why it matters

Fourteen of the 20 software deals in `config/precedents.csv` (2021-2025) are sponsor take-privates, from Medallia and Citrix to Smartsheet and Dayforce. In deals like these the financing, the covenant package and the stock-comp treatment decide whether the returns work. An analyst who can rebuild the numbers from filings, rather than from a terminal, can check any of them.

## What was built

| Component | What it does |
|---|---|
| EDGAR pipeline (`edgar.py`, `xbrl.py`, `metrics.py`) | Company facts from the SEC XBRL API: concept fallback chains, LTM from 10-K and 10-Q periods, point-in-time cut-offs, share classes summed, a citation (concept, form, filing date, accession) for every number |
| Trading comps (`comps.py`) | 18 software companies: EV, EV / revenue, EV / adj. EBITDA, growth-adjusted EV / revenue, Rule of 40, quartiles, EV / revenue vs growth regression |
| Precedents (`precedents.py`, `config/precedents.csv`) | 20 announced software deals (2021-2025), each with its source; multiples computed from the target's filings dated before the announcement; implied value reconciled to the announced headline |
| Excel LBO (`lbo/workbook.py`) | Sources and uses, operating model, revolver / term loan B / senior notes with a cash sweep, covenant tests, balance sheet, returns; base, downside and downside-plus-amendment cases; entry / exit and leverage sensitivities; LBO affordability; football field; merger consequences; a Checks sheet |
| Python replica (`lbo/model.py`) | The same model written independently; `verify.py` compares every marked workbook cell after recalculation |
| Merger consequences (`merger.py`) | Accretion / dilution for the strategic buyer, synergies to break even, stock-mix by synergies grid |
| IC memo (`memo.py`, `charts.py`) | Six pages: recommendation, business profile, valuation, LBO structure and returns, downside and covenants, strategic alternative and diligence questions |

## Data and tools

- **Filings:** SEC EDGAR XBRL company facts (`data.sec.gov/api/xbrl/companyfacts`), with the SEC's required identifying User-Agent and rate limit.
- **Prices:** Yahoo Finance chart endpoint (daily closes, 52-week range), with Tiingo as the fallback when `MDL_TIINGO_API_KEY` is set.
- **Precedent terms:** the announcement for each deal: 14 SEC 8-K exhibits, five acquirer press releases and one news report (Informatica, where the SEC 8-K confirms the agreement but its exhibit text was not retrieved). Every row has its URL.
- **No Capital IQ, FactSet, PitchBook or Mergermarket data.** Multiples are computed, not looked up.
- **Stack:** Python 3.11+, pandas, openpyxl, LibreOffice (or Excel on Windows) to recalculate, matplotlib, reportlab, pytest.

## Methodology

**LTM from filings.** For each line item the first concept in a fallback chain that reports a period wins (companies switch tags, for example to `RevenueFromContractWithCustomerExcludingAssessedTax` after ASC 606). LTM is the latest fiscal year, or year-to-date plus the last fiscal year minus the prior year-to-date, or the sum of four quarters. Within a period the latest filing wins, so restatements apply.

**Point in time for precedents.** A precedent's shares, debt, cash and LTM figures use only facts filed before the announcement day. A later 10-K/A cannot change a deal multiple after the fact.

**Reconciliation.** Offer price x diluted shares (and plus net debt) is compared with the headline value in the announcement, on the basis the release states (equity or enterprise value; many say only "valued at", in which case the nearer basis is used). Deals more than 10% away are shown but kept out of the statistics: the gap usually means the share count misses a class or an option overhang.

**Stock comp.** Adjusted EBITDA (operating income + D&A + stock comp) is the market convention and is used for comps and precedents. For the LBO, a share of revenue (5% by default) is assumed to be paid in cash to replace stock awards after the take-private, and a management incentive takes 10% of the equity gain. Debt is sized, covenants are tested and the exit is priced on this PF EBITDA, not on the add-back.

**Debt.** Undrawn revolver, a 1%-amortising term loan B with a 75% cash sweep, and fixed-rate senior notes. Interest is charged on opening balances, so the model has no circular references. The revolver funds any shortfall below minimum cash.

**Covenant.** Maximum net debt / PF EBITDA, opening with a 30% EBITDA cushion to closing leverage (rounded to 0.25x) and stepping down 0.5x a year. Broadly syndicated term loans are usually covenant-lite; this test stands in for the revolver's springing covenant or a private-credit maintenance covenant.

**Cases.** Base; downside (growth falls to 0-3%, margin up to 5 points below LTM before recovering); and the downside with an amendment at the start of year 3 (term loan margin +300 bps, 2% fee, covenant reset 1.0x looser).

**Sensitivities.** Because debt is sized on PF EBITDA, a different entry price changes only the equity cheque and the advisory fee, so the entry x exit grid is exact in closed form; tests confirm it against full re-runs. The leverage table uses five full copies of the model at different term loan sizes. LBO affordability solves for the highest price that earns the target IRR.

**Merger consequences.** Pro forma EPS on LTM pre-tax income taxed at one normalised rate for both companies, so a one-off tax item (a released valuation allowance, for example) does not drive the answer; acquired intangibles amortised; full run-rate synergies.

**Checks.** The Checks sheet totals structural tests for every model copy: balance sheet balances each year, sources equal uses, no negative debt, revolver within its commitment, Excel's IRR equals MOIC^(1/5) - 1, the sensitivity centre equals the base case, every precedent has a source. Business warnings (covenant breaches, revolver draws, cash below minimum) are listed separately as flags.

## Key findings

A hypothetical take-private of DocuSign (DOCU) at a 30% premium: $106.82 a share against $82.17 on 2026-10-30, financials to the quarter ended 2026-07-31, from a snapshot taken 2026-11-01. It illustrates the method; no bid exists. The figures below are in `outputs/summary.md`, every number the memo uses is in `outputs/facts.json`, and the memo is `outputs/ic_memo.pdf`.

- **The memo recommends against paying $106.82.** The base case returns 14.7% (1.99x) against a 20% hurdle. A 20% return supports $90.68 (a 10% premium); 25% supports $79.13, below the unaffected price.
- **Stock comp changes the answer.** It is 18.0% of revenue. Replacing 5% of revenue with cash takes the margin from 33.6% (adjusted) to 28.6%, so the 17.8x entry multiple on adjusted EBITDA is 20.9x on the EBITDA that debt is sized on. Each further point of revenue paid in cash costs 0.9 points of IRR.
- **The return is EBITDA growth.** In the base case 89% of the sponsor's equity gain comes from EBITDA growth at a constant multiple and 25% from debt paydown; fees take 3% and the management incentive 11%. The exit multiple equals the entry multiple by default, so multiple expansion adds nothing.
- **Leverage barely helps.** Total debt of 5.0x to 7.0x PF EBITDA moves IRR from 14.2% to 15.2%, about half a point per turn, against a term loan at 7.0% and notes at 7.75%.
- **The downside is a weak return, not a loss.** With growth of 0-3% and margins up to five points below LTM, IRR is 1.6% (1.08x) and net leverage peaks at 6.1x. The covenant is not breached; headroom bottoms at 21% in year 2. It breaks only if the downside's shortfall against the base case is 1.39 times as deep, in year 3 at a PF margin of 21.3% (`breach_point` in `lbo/model.py`, which re-runs the cross-checked model). The covenant itself is an assumption (a 30% cushion to closing leverage). The amendment case (term loan margin +300 bps, a 2% fee and a covenant reset in year 3) prices an amendment this downside does not need: it lowers IRR to 1.2%.
- **On revenue multiples the offer looks cheap against precedents, and how cheap depends on which deals count.** 6.0x LTM revenue against a median of 6.6x for 18 trading comparables and 6.9x for the 12 precedents that reconcile to their announced value. The 8 that do not reconcile all fall short of their announced value (by 11% to 33%), the pattern of share counts that miss options, RSUs and convertibles at the offer price, and they are the richer deals: at announced values all 20 have a median of 9.1x, and the 8 alone 11.3x. The 30% premium compares with a 32% median stated premium (17 deals). Across the comps, EV/revenue rises 0.37x per point of growth (R-squared 0.41), which puts DOCU at 5.2x on its 8.6% growth against 4.6x unaffected.
- **As a strategic deal it is dilutive.** Salesforce paying half in stock and half in cash, with an assumed $300m of synergies, is 8.8% dilutive to EPS; zero accretion needs $1,451m of pre-tax synergies.
- **The workbook and the Python replica agree.** After recalculation in Excel, 1,345 cells compared with zero mismatches and zero workbook check errors; base, downside and amendment IRRs match to four decimal places (14.70%, 1.56%, 1.20%).

**Limits.** Eight of the 20 precedents (PFPT-2021, MDLA-2021, SAIL-2022, COUP-2022, XM-2023, AYX-2023, HCP-2024, ALTR-2024) do not reconcile within 10% of their announced value and are left out of the quartiles; a treasury-method fully diluted share count from each target's option and RSU disclosures would bring them in, and is not built. Precedent EV/EBITDA is not usable here: its 75th percentile is 107.7x, because the targets had little EBITDA, so the football field marks that bar as off scale. Operating cases, the covenant, the 5% cash-comp replacement, the $300m synergies and the base rate are assumptions in `config/`, not sourced figures. Sponsor equity is $15.0bn (71% of sources); the model does not test whether equity of that size is financeable.

The same workbook-against-Python cross-check also runs on the synthetic snapshot (`techdeal build --synthetic`), which needs no network.

## Insight demonstrated

- Stock comp is a cost: valuing a software LBO on EBITDA that adds it back overstates both debt capacity and exit value.
- Precedent multiples need a point-in-time cut and a reconciliation to the announced value before they are worth a median.
- A model is only as good as its check: an independent replica that must match the workbook cell by cell catches the formula errors a green "no #REF!" scan cannot.

## Employer takeaway

Relevant to investment banking (M&A, leveraged finance), private equity and private credit: a full LBO with financing structure, covenant analysis and special situations, valuation from primary sources rather than a data terminal, and the merger maths a strategic buyer would run, delivered as an auditable workbook and an IC memo.

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env                                 # set TECHDEAL_SEC_USER_AGENT="Your Name your@email"
techdeal validate-config
techdeal snapshot                                    # filings and prices into snapshot/
techdeal build                                       # workbook, recalculation, cross-check, charts, memo into outputs/
pytest
```

`techdeal build --synthetic` runs the whole pipeline offline on invented data (output in `outputs/synthetic/`, marked SYNTHETIC on every page). Recalculation needs LibreOffice (`soffice`) or, on Windows, Excel with `pip install pywin32`; `--no-recalc` builds the workbook without the cross-check.

## Repository layout

```
config/          universe, XBRL concept chains, LBO and merger assumptions, precedents.csv
snapshot/        filings and prices pulled by `techdeal snapshot` (JSON with SHA-256 manifest)
src/techdeal/    edgar, xbrl, metrics, prices, comps, precedents, snapshot, synthetic,
                 lbo/ (inputs, model, workbook, recalc), merger, valuation, verify, charts, memo, build, cli
tests/           57 tests: XBRL and LTM logic, snapshot, comps, precedents, LBO mechanics,
                 workbook recalculation and cross-check, merger, fetchers, CLI
outputs/         tech_deal_lab.xlsx, ic_memo.pdf, charts, facts.json, summary.md
```

## What the model does not do

- No tax step-up, NOL usage or interest-deductibility cap (US section 163(j)); taxes are pre-tax income at a flat rate, floored at zero.
- Annual periods; a flat base-rate assumption by year rather than a forward curve; no PIK or holdco debt.
- No management case or quality-of-earnings adjustments; operating cases are assumptions in `config/lbo.yml`.
- The exit multiple equals the entry multiple by default, so a higher premium also raises the exit value; set `exit_multiple` to a number to fix it.
- Precedent terms are as first announced; later price changes are not reflected. Headline values that say only "valued at" are matched to the nearer of equity value and enterprise value.
- Yahoo's chart endpoint is unofficial; Tiingo is the fallback.

## Licence

MIT. Data from SEC EDGAR is public; the announcement texts belong to their publishers and are linked, not copied.
