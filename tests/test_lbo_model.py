import dataclasses

import pytest

from techdeal.build import value_creation
from techdeal.lbo import model
from techdeal.lbo.inputs import YEARS, Target, load_assumptions


@pytest.fixture(scope="module")
def setup(snap):
    t = Target.from_record(snap["companies"]["TGTX"], snap["prices"]["TGTX"])
    a, _ = load_assumptions()
    return t, a, model.run_all(t, a)


def all_runs(res):
    return list(res.cases.values()) + list(res.leverage.values())


def test_sources_equal_uses_and_balance_sheet_balances(setup):
    _, _, res = setup
    for run in all_runs(res):
        assert run.tx.sources == pytest.approx(run.tx.uses)
        assert max(abs(x) for x in run.rows["bs_check"]) < 1e-6


def test_irr_is_the_root_of_the_equity_cash_flows(setup):
    _, _, res = setup
    for run in res.cases.values():
        cf = run.rows["equity_cf"]
        npv = sum(c / (1 + run.irr) ** i for i, c in enumerate(cf))
        assert abs(npv) < 1e-6
        assert run.irr == pytest.approx(run.moic ** (1 / YEARS) - 1)


def test_debt_mechanics(setup):
    _, a, res = setup
    for run in all_runs(res):
        r = run.rows
        for y in range(1, YEARS + 1):
            assert r["tlb_bal"][y] >= -1e-9 and r["rev_bal"][y] <= a.rev_commitment + 1e-9
            assert r["sweep"][y] <= a.sweep_pct * r["available"][y] + 1e-9
            assert r["mandatory"][y] == pytest.approx(min(r["tlb_bal"][y - 1], a.tlb_amort_pct * run.tx.tlb))
            assert r["notes_bal"][y] == run.tx.notes


def test_revolver_funds_a_cash_shortfall(snap):
    t = Target.from_record(snap["companies"]["TGTX"], snap["prices"]["TGTX"])
    a, _ = load_assumptions()
    bad = dataclasses.replace(a.cases["downside"], growth=(-0.25,) * 5, margin_change=(-0.25,) * 5)
    a2 = dataclasses.replace(a, cases={**a.cases, "downside": bad})
    run = model.run(t, a2, "downside", [9.0] * 5)
    assert max(run.rows["rev_bal"][1:]) > 0
    for y in range(1, YEARS + 1):
        drawn_out = run.rows["rev_bal"][y] >= a.rev_commitment - 1e-9
        assert run.rows["cash"][y] >= a.min_cash - 1e-9 or drawn_out
    assert max(abs(x) for x in run.rows["bs_check"]) < 1e-6


def test_case_ordering_and_amendment(setup):
    _, a, res = setup
    assert res.base.irr > res.downside.irr >= res.refi.irr
    for y in range(1, YEARS + 1):
        reset = a.refi_cov_reset if y >= a.refi_year else 0.0
        assert res.refi.rows["cov_max"][y] == pytest.approx(res.covenant[y - 1] + reset)
        assert (res.refi.rows["amend_fee"][y] > 0) == (y == a.refi_year)
        assert res.downside.rows["amend_fee"][y] == 0


def test_covenant_schedule_uses_excel_rounding(setup):
    _, a, res = setup
    opening = res.base.rows["net_leverage"][0] / (1 - a.cov_cushion)
    assert res.covenant[0] == model.xl_round(opening * 4) / 4
    assert [res.covenant[i] - res.covenant[i + 1] for i in range(YEARS - 1)] == [a.cov_step_down] * (YEARS - 1)
    assert model.xl_round(2.5) == 3 and model.xl_round(-2.5) == -3 and model.xl_round(0.125, 2) == 0.13


def test_entry_exit_grid_matches_full_reruns(setup):
    t, a, res = setup
    mid = len(a.multiple_steps) // 2
    assert res.irr_grid[mid][mid] == pytest.approx(res.base.irr, abs=1e-12)
    for j, i in ((0, 1), (4, 3), (1, 4)):
        price = res.entry_prices[j]
        a2 = dataclasses.replace(a, premium=price / t.price - 1, exit_multiple=res.exit_multiples[i])
        rerun = model.run(t, a2, "base", res.covenant)
        assert res.irr_grid[j][i] == pytest.approx(rerun.irr, abs=1e-10)
        assert res.moic_grid[j][i] == pytest.approx(rerun.moic, abs=1e-10)


def test_affordability_prices_earn_the_target_irr(setup):
    t, a, res = setup
    for irr, price in res.affordability.items():
        a2 = dataclasses.replace(a, premium=price / t.price - 1, exit_multiple=res.base.exit_multiple)
        assert model.run(t, a2, "base", res.covenant).irr == pytest.approx(irr, abs=1e-10)


def test_leverage_variant_with_zero_step_is_the_base_case(setup):
    _, a, res = setup
    assert res.leverage[a.tlb_multiple].irr == pytest.approx(res.base.irr, abs=1e-12)


def test_value_creation_adds_up(setup):
    _, a, res = setup
    vc = value_creation(res.base, a)
    assert abs(vc["residual"]) < 1e-6
    assert vc["multiple"] == pytest.approx(0.0)        # exit held at the entry multiple


def test_breach_point_is_the_edge_of_a_breach(setup):
    t, a, res = setup
    bp = model.breach_point(t, a, res.covenant)
    assert bp is not None and bp["net_leverage"] > bp["covenant"]
    k = bp["scale"]
    base, down = a.cases["base"], a.cases["downside"]
    from dataclasses import replace
    from techdeal.lbo.inputs import Case

    def breaches(scale):
        g = tuple(b + scale * (d - b) for b, d in zip(base.growth, down.growth))
        m = tuple(b + scale * (d - b) for b, d in zip(base.margin_change, down.margin_change))
        a2 = replace(a, cases={**a.cases, "x": Case("x", "x", g, m, False)})
        return bool(model.run(t, a2, "x", res.covenant).breach_years)

    assert breaches(k) and not breaches(k - 0.01)                 # the smallest scale that breaches
    assert (k > 1) == (not res.downside.breach_years)              # beyond the downside exactly when it holds
