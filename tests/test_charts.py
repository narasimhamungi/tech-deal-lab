"""Football field: a range far above the offer is clipped at the axis edge, not allowed to flatten the chart."""
from pathlib import Path

import matplotlib.pyplot as plt

from techdeal import charts


def _rows(top_high):
    return [{"method": "A", "low": 40.0, "high": 85.0}, {"method": "B", "low": 80.0, "high": 160.0},
            {"method": "C", "low": 160.0, "high": top_high}]


def test_off_scale_range_is_clipped_and_labelled(tmp_path, monkeypatch):
    seen = {}
    real_close = plt.close

    def grab(fig):
        ax = fig.axes[0]
        seen["xmax"] = ax.get_xlim()[1]
        seen["labels"] = [t.get_text() for t in ax.texts]
        real_close(fig)

    monkeypatch.setattr(plt, "close", grab)
    out = charts.football(_rows(640.0), 82.0, 107.0, tmp_path / "ff.png")
    assert out.exists()
    assert seen["xmax"] < 640            # axis does not stretch to the outlier
    assert any("off scale" in s and "$640" in s for s in seen["labels"])


def test_ordinary_ranges_are_not_marked_off_scale(tmp_path, monkeypatch):
    seen = {}
    real_close = plt.close
    monkeypatch.setattr(plt, "close", lambda fig: (seen.update(labels=[t.get_text() for t in fig.axes[0].texts]),
                                                    real_close(fig)))
    charts.football(_rows(200.0), 82.0, 107.0, Path(tmp_path / "ff2.png"))
    assert not any("off scale" in s for s in seen["labels"])
