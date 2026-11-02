"""Facts from SEC EDGAR company-facts JSON, merged over concept fallback
chains, with last-twelve-months and point-in-time logic.

Point in time: `filed_by` keeps only facts filed on or before a date, so a
precedent's multiples use what the market knew at announcement, not later
restatements. Within that cut-off the latest filing for a period wins.

LTM: if the latest period is a fiscal year, that is the LTM. Otherwise
LTM = latest year-to-date + last fiscal year - the same year-to-date a year
earlier (all three are reported in 10-Qs and 10-Ks as comparatives).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

KEEP_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT", "10-KT/A"}
ANNUAL_DAYS = (350, 380)
QUARTER_DAYS = (80, 100)


@dataclass(frozen=True)
class Fact:
    concept: str
    value: float
    end: dt.date
    start: dt.date | None
    form: str
    filed: dt.date
    accn: str
    fy: int | None = None
    fp: str | None = None

    @property
    def days(self) -> int | None:
        return (self.end - self.start).days + 1 if self.start else None

    @property
    def is_annual(self) -> bool:
        return self.days is not None and ANNUAL_DAYS[0] <= self.days <= ANNUAL_DAYS[1]

    def cite(self) -> str:
        return f"{self.concept} | {self.form} filed {self.filed} | accn {self.accn}"


@dataclass
class Ltm:
    value: float
    end: dt.date
    method: str
    facts: list[Fact] = field(default_factory=list)

    def cite(self) -> str:
        return f"{self.method}: " + "; ".join(f.cite() for f in self.facts)


def _date(text: str | None) -> dt.date | None:
    return dt.date.fromisoformat(text) if text else None


def load_facts(companyfacts: dict, concept: str, unit: str = "USD", taxonomy: str = "us-gaap") -> list[Fact]:
    node = (companyfacts.get("facts") or {}).get(taxonomy, {}).get(concept)
    if not node:
        return []
    out = []
    for item in node.get("units", {}).get(unit, []):
        if item.get("form") not in KEEP_FORMS or item.get("val") is None:
            continue
        out.append(Fact(concept, float(item["val"]), _date(item["end"]), _date(item.get("start")), item["form"],
                        _date(item["filed"]), item.get("accn", ""), item.get("fy"), item.get("fp")))
    return out


def series(companyfacts: dict, chain: list[str], unit: str = "USD", taxonomy: str = "us-gaap",
           filed_by: dt.date | None = None) -> list[Fact]:
    """One fact per (start, end) period: the first concept in the chain that
    reports the period, and within it the latest filing on or before filed_by."""
    best: dict[tuple, tuple[int, Fact]] = {}
    for rank, concept in enumerate(chain):
        for f in load_facts(companyfacts, concept, unit, taxonomy):
            if filed_by is not None and f.filed > filed_by:
                continue
            key = (f.start, f.end)
            current = best.get(key)
            if current is None or rank < current[0] or (rank == current[0] and f.filed > current[1].filed):
                best[key] = (rank, f)
    return sorted((f for _, f in best.values()), key=lambda f: (f.end, f.start or f.end))


def _one_year_before(d: dt.date) -> dt.date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


def ltm(facts: list[Fact], as_of_end: dt.date | None = None) -> Ltm | None:
    """Last twelve months ending at the latest period end on or before as_of_end."""
    durations = [f for f in facts if f.start is not None and (as_of_end is None or f.end <= as_of_end)]
    if not durations:
        return None
    latest_end = max(f.end for f in durations)
    at_end = [f for f in durations if f.end == latest_end]
    annual = [f for f in at_end if f.is_annual]
    if annual:
        return Ltm(annual[0].value, latest_end, "fiscal year", [annual[0]])
    ytd = max(at_end, key=lambda f: f.days)
    target = _one_year_before(latest_end)
    prior = [f for f in durations if abs((f.end - target).days) <= 10 and abs(f.days - ytd.days) <= 15]
    if prior:
        prior_ytd = min(prior, key=lambda f: abs((f.end - target).days))
        fiscal = [f for f in durations if f.is_annual and prior_ytd.end < f.end < latest_end]
        if fiscal:
            fy = max(fiscal, key=lambda f: f.end)
            return Ltm(ytd.value + fy.value - prior_ytd.value, latest_end, "YTD + fiscal year - prior YTD",
                       [ytd, fy, prior_ytd])
    quarters = [f for f in durations if QUARTER_DAYS[0] <= f.days <= QUARTER_DAYS[1] and f.end > target]
    quarters = sorted({f.end: f for f in quarters}.values(), key=lambda f: f.end)
    if len(quarters) == 4 and quarters[-1].end == latest_end:
        return Ltm(sum(f.value for f in quarters), latest_end, "sum of four quarters", quarters)
    return None


def instant(facts: list[Fact], on: dt.date | None = None) -> Fact | None:
    points = [f for f in facts if f.start is None and (on is None or f.end <= on)]
    return max(points, key=lambda f: (f.end, f.filed)) if points else None


def instant_total(companyfacts: dict, concept: str, unit: str = "shares", taxonomy: str = "dei",
                  filed_by: dt.date | None = None) -> Fact | None:
    """Latest filing's total for an instant concept. A company with several
    share classes reports one cover-page value per class under the same
    concept and filing (company facts drop the class dimension), so the
    values that share an accession number and date are summed."""
    groups: dict[tuple[str, dt.date], list[Fact]] = {}
    for f in load_facts(companyfacts, concept, unit, taxonomy):
        if f.start is None and (filed_by is None or f.filed <= filed_by):
            groups.setdefault((f.accn, f.end), []).append(f)
    if not groups:
        return None
    (accn, end), facts = max(groups.items(), key=lambda kv: (kv[1][0].filed, kv[0][1]))
    distinct = {f.value for f in facts}  # a value repeated in one filing is one class, not two
    first = facts[0]
    return Fact(concept, float(sum(distinct)), end, None, first.form, first.filed, accn, first.fy, first.fp)


def fiscal_years(facts: list[Fact], n: int = 3, as_of_end: dt.date | None = None) -> list[Fact]:
    annual = [f for f in facts if f.is_annual and (as_of_end is None or f.end <= as_of_end)]
    by_end = {f.end: f for f in sorted(annual, key=lambda f: f.filed)}
    return [by_end[e] for e in sorted(by_end)[-n:]]


def latest_quarter(facts: list[Fact], as_of_end: dt.date | None = None) -> Fact | None:
    q = [f for f in facts if f.start is not None and QUARTER_DAYS[0] <= f.days <= QUARTER_DAYS[1]
         and (as_of_end is None or f.end <= as_of_end)]
    return max(q, key=lambda f: (f.end, f.filed)) if q else None
