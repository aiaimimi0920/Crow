from datetime import date

import pytest

from scripts.analysis.city_resale_signrefill import (
    decision,
    histories,
    origin,
    sources,
    windows,
)
from scripts.analysis.run_city_resale_signeddepth import history


@pytest.fixture(scope="module")
def data():
    return histories(history({"sources": {}, "code_sha256": {}})[0]["北京"], sources())


@pytest.mark.parametrize(
    "t,expected",
    [
        ("2023-06-03", ""),
        ("2023-06-12", "SAPH"),
        ("2023-06-28", "SAPH"),
        ("2023-07-12", "SALPH"),
        ("2024-10-12", "PH"),
        ("2024-11-12", "SALRPH"),
    ],
)
def test_first_visible_edition(data, t, expected):
    name = "b_ok" if t < "2023-07" or t == "2024-10-12" else "c_ok"
    assert "".join(k for k, v in data.items() if windows(v, t)[name]) == expected


def test_reprint_neither_overwrites_conflicts_nor_moves_dates(data):
    m = date(2023, 9, 1)
    assert [r.units for r in data["A"][m]] == [14262, 14261, 14261]
    assert [r.units for r in data["K"][m]] == [14262, 14261]
    assert not {date(2023, 5, 1), date(2024, 9, 1)} & data["K"].keys()
    assert [r.units for r in data["H"][date(2024, 9, 1)]] == [13274, 14349]
    assert data["R"][date(2023, 5, 1)][0].public == date(2024, 10, 29)


def test_different_reprint_rejected():
    rows = sources()
    rows[3]["anchor"] = rows[3]["anchor"].replace("13274", "14349")
    with pytest.raises(ValueError, match="incompatible"):
        histories({}, rows)


def test_rebuild_can_cancel_prior_action():
    v = {"steady": True, "net": False, "b_ok": True, "c_ok": True}
    versions = {"K": v, "S": {**v, "steady": False}}
    assert decision(-4, True, True, False, versions) == {"K": 2, "S": -4, "V": -4}


def test_volume_control_only_on_new_data():
    old = {"steady": False, "net": False, "b_ok": True, "c_ok": False}
    versions = {"K": old, "S": {**old, "net": True, "c_ok": True}}
    assert decision(-2, True, False, False, versions) == {"K": -2, "S": -2, "V": 1}
    assert decision(-2, True, False, True, versions)["S"] == 1
    assert decision(-2, False, True, True, versions)["V"] == -2
    assert decision(2, True, True, True, versions)["S"] == 2
    old.update(c_ok=True)
    assert decision(-2, True, False, False, versions)["V"] == -2


def test_peer_clock_required():
    t = "2024-11-12"
    w = {"origin": t, "issued_on": "2024-11-15"}
    with pytest.raises(ValueError, match="peer clock"):
        origin(
            w,
            {"forecast_pct": {"J": -1}},
            {t: ({"issued_on": t}, None, None)},
            {},
            {},
            {},
        )
