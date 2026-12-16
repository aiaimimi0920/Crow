import pytest

from scripts.analysis.city_volume_absorption import decide, editions
from scripts.analysis.run_city_volume_absorption import EXTRA, SOURCE, replace_report


@pytest.mark.parametrize("side", [-1, 1])
def test_signed_half_change_and_strict_volume_boundaries(side):
    c = {
        "volume": {"week": -7 * side, "year": 5 * side},
        "previous_week": -3 * side,
        "forecast_pct": {**dict.fromkeys("UQTD", 2 * side), "B": -side},
    }
    a = [1000 + side] * 6
    b = [1000 + 2 * side] * 6
    assert decide(c, a + b)["forecast_pct"]["B"] == 2 * side
    c["previous_week"] = -4 * side
    assert decide(c, a + b)["forecast_pct"]["B"] == -side
    assert decide(c, a + b)["forecast_pct"]["Y"] == 2 * side
    assert decide(c, b + a)["forecast_pct"]["B"] == 2 * side
    assert decide(c, a + a)["forecast_pct"]["B"] == 2 * side


def test_catalog_keeps_early_history_separate_and_rejects_late_reports():
    first, early = editions(SOURCE.read_bytes(), EXTRA.read_bytes())
    assert len(early) == 5 and "2021-11" not in early and "2021-12" not in early
    assert first["2022-07"]["code"] == "AP202207041575757955"
    assert first["2022-07"]["cities"]["厦门"] is None
    assert early["2021-02"]["cities"]["扬州"] is None
    with pytest.raises(ValueError, match="not available"):
        replace_report({"origin": "2021-03-12"}, {"2021-03": {"public": "2021-03-12"}})
