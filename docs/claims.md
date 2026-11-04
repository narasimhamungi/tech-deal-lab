# Claims ledger

Generated 2026-11-04 from the 2026-11-01 live run (19 companies, 20 precedents). Tags: Demonstrated / Inferred / Assumed / Unsupported.

| Claim | Tag | Evidence |
|---|---|---|
| Formula-driven Excel LBO with base, downside and amendment cases, covenant tests, sensitivities, zero-error Checks sheet | Demonstrated (synthetic and live) | workbook Checks sheet; `outputs/` |
| Excel and an independent Python replica agree cell by cell, IRR to 4 dp | Demonstrated on the live snapshot | `verify.py` run: 1,345 cells compared, 0 mismatches; IRRs base 14.70%, downside 1.56%, amendment 1.20% |
| Comps and precedent multiples computed from SEC XBRL filings, point in time for precedents | Demonstrated on the live snapshot; 12 of 20 precedents pass reconciliation | `snapshot/` manifest, `precedents.csv`, `facts.json` |
| 20 precedents, each with a source | Demonstrated | `precedents.csv` (14 SEC 8-K exhibits, 5 acquirer releases, 1 news report) |
| Hypothetical DocuSign take-private: 14.7% base IRR at $106.82; recommendation do not proceed | Demonstrated as model output; operating cases, covenant terms, 5% cash comp and synergies are assumptions | `outputs/summary.md`, IC memo |
| Any statement that a real bid or transaction exists | Unsupported — must not appear anywhere in README/memo | — |
| "No Capital IQ or Mergermarket" (comps/precedents built from filings only) | Demonstrated (scope) | `precedents.csv` sourcing |
| Precedent EV/EBITDA median 38.7x / football-field axis | Flag: 8 of 20 precedents fail the 10% reconciliation and the high end is driven by low-EBITDA targets — README should mark this n.m. or footnote it, not state it as a clean median | `outputs/summary.md` review findings |
| Downside + amendment case | Flag: as built, the downside never breaches the covenant, so the amendment case has no trigger — README should not claim the amendment is a response to a breach unless `config/lbo.yml` cushion is tightened | review findings, 2026-11-01 |
| $15bn sponsor equity (71% of sources) is financeable | Unsupported — not tested | — |

## Action (overclaim fixes)
1. If README states the 38.7x precedent median without qualification, add: "8 of 20 precedents fail 10% reconciliation; high end driven by low-EBITDA targets — treat as indicative, not clean."
2. If README implies the amendment case responds to a covenant breach, correct to: "modeled as a pricing sensitivity; the downside case does not breach under current assumptions."
