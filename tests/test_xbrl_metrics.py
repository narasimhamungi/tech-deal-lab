import datetime as dt

import pytest

from techdeal import metrics, xbrl

D = dt.date.fromisoformat
REV = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"]


def test_chain_prefers_first_concept_and_keeps_old_tag_history(facts):
    s = xbrl.series(facts, REV)
    by_end = {(f.start, f.end): f for f in s}
    assert by_end[(D("2023-02-01"), D("2024-01-31"))].concept == REV[0]      # new tag wins the overlap
    assert by_end[(D("2022-02-01"), D("2023-01-31"))].concept == "Revenues"  # history only under the old tag


def test_latest_filing_wins_unless_filed_after_the_cut(facts):
    fy = lambda s: [f for f in s if f.end == D("2025-01-31") and f.is_annual][0]  # noqa: E731
    assert fy(xbrl.series(facts, REV)).value == 1010e6                     # 10-K/A restatement
    assert fy(xbrl.series(facts, REV, filed_by=D("2025-05-01"))).value == 1000e6


def test_non_periodic_forms_are_ignored(facts):
    assert all(f.form in xbrl.KEEP_FORMS for f in xbrl.series(facts, REV))


def test_ltm_from_ytd_plus_fiscal_year_minus_prior_ytd(facts):
    ltm = xbrl.ltm(xbrl.series(facts, REV))
    assert ltm.end == D("2025-07-31")
    assert ltm.method == "YTD + fiscal year - prior YTD"
    assert ltm.value == pytest.approx((540 + 1010 - 480) * 1e6)


def test_ltm_point_in_time_uses_the_last_10k_before_the_quarter_was_filed(facts):
    ltm = xbrl.ltm(xbrl.series(facts, REV, filed_by=D("2025-04-01")))
    assert ltm.method == "fiscal year" and ltm.end == D("2025-01-31") and ltm.value == 1000e6


def test_ltm_sum_of_four_quarters():
    q = [xbrl.Fact("R", v, D(e), D(s), "10-Q", D(e) + dt.timedelta(days=40), "a")
         for v, s, e in ((10, "2024-10-01", "2024-12-31"), (11, "2025-01-01", "2025-03-31"),
                         (12, "2025-04-01", "2025-06-30"), (13, "2025-07-01", "2025-09-30"))]
    ltm = xbrl.ltm(q)
    assert ltm.method == "sum of four quarters" and ltm.value == 46


def test_ltm_none_without_enough_periods():
    q = [xbrl.Fact("R", 10, D("2025-09-30"), D("2025-07-01"), "10-Q", D("2025-11-01"), "a")]
    assert xbrl.ltm(q) is None


def test_instant_total_sums_share_classes_of_one_filing(facts):
    f = xbrl.instant_total(facts, "EntityCommonStockSharesOutstanding")
    assert f.value == 120e6 and f.end == D("2025-08-30")
    assert xbrl.instant_total(facts, "EntityCommonStockSharesOutstanding", filed_by=D("2025-04-01")).value == 95e6


def test_company_record(facts, concepts):
    rec = metrics.company_record("FIX", 1, facts, concepts)
    ltm = rec["ltm"]
    assert rec["ltm_end"] == "2025-07-31"
    assert ltm["revenue"] == pytest.approx(1070)
    assert ltm["operating_income"] == pytest.approx(60 + 100 - 50)
    assert ltm["sbc"] == pytest.approx(80 + 150 - 70)
    assert ltm["capitalized_software"] == pytest.approx(6 + 10 - 5)
    assert rec["ltm_prior_revenue"] is None                        # no LTM ending 2024-07-31 can be built
    assert "no revenue LTM one year earlier; growth not computed" in rec["flags"]
    bal = rec["balance"]
    assert bal["debt"] == 250 and rec["provenance"]["balance.debt_basis"] == "current + non-current debt"
    assert bal["equity"] == 800 and rec["provenance"]["balance.equity"] == "total assets - total liabilities"
    assert bal["cash"] == 300 and bal["st_investments"] == 100
    assert rec["shares"]["diluted"] == 120                          # larger of 120 (cover, two classes) and 118
    assert "accn" in rec["provenance"]["revenue"]


def test_company_record_point_in_time(facts, concepts):
    rec = metrics.company_record("FIX", 1, facts, concepts, filed_by=D("2025-04-01"))
    assert rec["ltm_end"] == "2025-01-31" and rec["ltm"]["revenue"] == 1000
    assert rec["ltm_prior_revenue"] == 900
    assert rec["shares"]["diluted"] == 95


def test_record_without_revenue_raises(concepts):
    with pytest.raises(metrics.MetricsError):
        metrics.company_record("X", 2, {"facts": {}}, concepts)
