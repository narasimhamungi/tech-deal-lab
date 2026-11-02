"""Shared fixtures. Everything here is synthetic: a fictional company's SEC
company-facts JSON built by hand, and the synthetic snapshot."""
from __future__ import annotations

import pytest

from techdeal import synthetic
from techdeal.lbo import recalc

needs_engine = pytest.mark.skipif(not recalc.engine_available(),
                                  reason="LibreOffice (or Excel + pywin32 on Windows) not installed")


def fact(val, end, filed, form, accn, start=None, fy=None, fp=None):
    out = {"end": end, "val": val, "filed": filed, "form": form, "accn": accn, "fy": fy, "fp": fp}
    if start:
        out["start"] = start
    return out


def companyfacts() -> dict:
    """Fixture Software Inc. (fictional), fiscal year ending 31 January.

    FY2025 revenue 1,000 (10-K filed 2025-03-15), restated to 1,010 by a
    10-K/A filed 2025-06-01. H1 FY2026 to 2025-07-31: 540 vs 480 a year
    earlier (10-Q filed 2025-09-05). FY2023 revenue only under the old
    'Revenues' tag. Two share classes on the cover page.
    """
    k25, k25a, q2 = "0000000001-25-000010", "0000000001-25-000020", "0000000001-25-000030"
    k24 = "0000000001-24-000010"
    usd = lambda items: {"units": {"USD": items}}  # noqa: E731
    rev_new = [
        fact(900, "2024-01-31", "2024-03-15", "10-K", k24, "2023-02-01", 2024, "FY"),
        fact(900, "2024-01-31", "2025-03-15", "10-K", k25, "2023-02-01", 2025, "FY"),
        fact(1000, "2025-01-31", "2025-03-15", "10-K", k25, "2024-02-01", 2025, "FY"),
        fact(1010, "2025-01-31", "2025-06-01", "10-K/A", k25a, "2024-02-01", 2025, "FY"),
        fact(480, "2024-07-31", "2025-09-05", "10-Q", q2, "2024-02-01", 2026, "Q2"),
        fact(540, "2025-07-31", "2025-09-05", "10-Q", q2, "2025-02-01", 2026, "Q2"),
        fact(280, "2025-07-31", "2025-09-05", "10-Q", q2, "2025-05-01", 2026, "Q2"),
        fact(5000, "2025-01-31", "2025-03-01", "8-K", "x", "2024-02-01"),       # not a 10-K/10-Q: ignored
    ]
    rev_old = [fact(800, "2023-01-31", "2023-03-15", "10-K", "0000000001-23-000010", "2022-02-01", 2023, "FY"),
               fact(999, "2024-01-31", "2024-03-15", "10-K", k24, "2023-02-01", 2024, "FY")]  # loses to new tag

    def flows(fy, h1, h1_prior):
        return [fact(fy, "2025-01-31", "2025-03-15", "10-K", k25, "2024-02-01", 2025, "FY"),
                fact(h1_prior, "2024-07-31", "2025-09-05", "10-Q", q2, "2024-02-01", 2026, "Q2"),
                fact(h1, "2025-07-31", "2025-09-05", "10-Q", q2, "2025-02-01", 2026, "Q2")]

    gaap = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": usd(rev_new),
        "Revenues": usd(rev_old),
        "OperatingIncomeLoss": usd(flows(100, 60, 50)),
        "NetIncomeLoss": usd(flows(80, 50, 40)),
        "IncomeTaxExpenseBenefit": usd(flows(20, 12, 10)),
        "DepreciationDepletionAndAmortization": usd(flows(40, 22, 20)),
        "ShareBasedCompensation": usd(flows(150, 80, 70)),
        "NetCashProvidedByUsedInOperatingActivities": usd(flows(300, 170, 150)),
        "PaymentsToAcquirePropertyPlantAndEquipment": usd(flows(20, 11, 10)),
        "PaymentsToDevelopSoftware": usd(flows(10, 6, 5)),
        "CashAndCashEquivalentsAtCarryingValue": usd([
            fact(250, "2025-01-31", "2025-03-15", "10-K", k25), fact(300, "2025-07-31", "2025-09-05", "10-Q", q2)]),
        "ShortTermInvestments": usd([fact(100, "2025-07-31", "2025-09-05", "10-Q", q2)]),
        "LongTermDebtCurrent": usd([fact(50, "2025-07-31", "2025-09-05", "10-Q", q2)]),
        "LongTermDebtNoncurrent": usd([fact(200, "2025-07-31", "2025-09-05", "10-Q", q2)]),
        "Assets": usd([fact(2000, "2025-07-31", "2025-09-05", "10-Q", q2)]),
        "Liabilities": usd([fact(1200, "2025-07-31", "2025-09-05", "10-Q", q2)]),
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [
            fact(118e6, "2025-07-31", "2025-09-05", "10-Q", q2, "2025-05-01", 2026, "Q2")]}},
    }
    for key in list(gaap):
        for item in gaap[key]["units"].get("USD", []):
            item["val"] = item["val"] * 1e6 if key != "WeightedAverageNumberOfDilutedSharesOutstanding" else item["val"]
    dei = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        fact(100e6, "2025-08-30", "2025-09-05", "10-Q", q2), fact(20e6, "2025-08-30", "2025-09-05", "10-Q", q2),
        fact(95e6, "2025-03-01", "2025-03-15", "10-K", k25)]}}}
    return {"cik": 1, "entityName": "Fixture Software Inc.", "facts": {"us-gaap": gaap, "dei": dei}}


@pytest.fixture
def facts() -> dict:
    return companyfacts()


@pytest.fixture
def concepts() -> dict:
    import yaml

    from techdeal.settings import CONFIG_DIR
    return yaml.safe_load((CONFIG_DIR / "xbrl_concepts.yml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def snap() -> dict:
    return synthetic.snapshot()
