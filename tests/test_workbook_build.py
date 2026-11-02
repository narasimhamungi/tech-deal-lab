"""The workbook: formula discipline, recalculation, the Excel/Python
cross-check, and that a changed input flows through. Tests that need a
spreadsheet engine are skipped when none is installed."""
import dataclasses

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from techdeal import build, cli
from techdeal.lbo import model, recalc
from techdeal.lbo.inputs import Target, load_assumptions
from tests.conftest import needs_engine

ERRORS = ("#VALUE!", "#DIV/0!", "#REF!", "#NAME?", "#NULL!", "#NUM!", "#N/A")


@pytest.fixture(scope="module")
def built(tmp_path_factory, snap):
    out = tmp_path_factory.mktemp("build")
    return build.run(snap, out, do_recalc=recalc.engine_available())


def test_projection_columns_are_formulas_only(built):
    wb = load_workbook(built.workbook)
    for name in ("Base", "Downside", "Refi", "Leverage"):
        ws = wb[name]
        for row in ws.iter_rows(min_col=4, max_col=8):
            for cell in row:
                if isinstance(cell.value, (int, float)):
                    pytest.fail(f"{name}!{cell.coordinate} is a hard-coded number in a projection column")
    names = set(wb.defined_names.keys())
    assert {"Premium", "Tax_Rate", "TLB_Multiple", "Min_Cash", "Merger_Synergies"} <= names
    assert wb.calculation.fullCalcOnLoad


def test_outputs_exist(built):
    names = {p.name for p in built.files}
    assert {"tech_deal_lab.xlsx", "football_field.png", "leverage_vs_covenant.png", "facts.json", "summary.md",
            "ic_memo.pdf"} <= names
    pdf = PdfReader(str(built.out_dir / "ic_memo.pdf"))
    assert len(pdf.pages) == 6
    assert "SYNTHETIC" in pdf.pages[0].extract_text()


@needs_engine
def test_recalculated_workbook_matches_python(built):
    rep = built.verification
    assert rep is not None and rep.ok, rep.summary()
    assert rep.compared > 1000
    for case, (excel, python) in rep.irr_4dp.items():
        assert excel == python
    wb = load_workbook(built.workbook, data_only=True)
    bad = [f"{ws.title}!{c.coordinate}" for ws in wb for row in ws.iter_rows() for c in row
           if isinstance(c.value, str) and c.value in ERRORS]
    assert not bad, bad[:10]


@needs_engine
def test_a_changed_input_flows_through(built, snap, tmp_path):
    """Change the premium in the workbook, recalculate, and compare with the
    Python model run at the same premium."""
    path = tmp_path / "changed.xlsx"
    wb = load_workbook(built.workbook)
    cell = wb.defined_names["Premium"].attr_text.split("!")[1].replace("$", "")
    wb["Inputs"][cell] = 0.15
    wb.save(path)
    recalc.recalc(path)
    sheet, irr_cell = built.cellmap["base.irr"]
    got = load_workbook(path, data_only=True)[sheet][irr_cell].value
    t = Target.from_record(snap["companies"]["TGTX"], snap["prices"]["TGTX"])
    a, _ = load_assumptions()
    expected = model.run_all(t, dataclasses.replace(a, premium=0.15)).base.irr
    assert got == pytest.approx(expected, abs=1e-6)
    assert abs(got - built.facts["cases"]["base"]["irr"]) > 0.001   # exit tracks the entry multiple, so IRR moves less


def test_cli_validate_and_build_without_recalc(tmp_path, capsys):
    assert cli.main(["validate-config"]) == 0
    assert "20 deals" in capsys.readouterr().out
    assert cli.main(["build", "--synthetic", "--out", str(tmp_path), "--no-recalc", "--no-memo"]) == 0
    assert (tmp_path / "tech_deal_lab.xlsx").exists() and not (tmp_path / "ic_memo.pdf").exists()


def test_cli_reports_a_missing_snapshot(tmp_path, capsys):
    assert cli.main(["build", "--snapshot", str(tmp_path / "none")]) == 2
    assert "techdeal snapshot" in capsys.readouterr().err
