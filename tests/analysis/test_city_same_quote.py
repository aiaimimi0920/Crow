import pytest

from scripts.analysis.run_city_same_quote import decide, replay


def test_withdrawal_is_not_a_new_warning() -> None:
    ticks = [1000, 1000, 1010]
    assert decide(1, -0.5, ticks, 999)["forecast_pct"] == {
        "N": 1,
        "I": 1,
        "B": -0.5,
        "M": -0.5,
        "A": 1,
        "W": -0.5,
        "H": 0.5,
    }
    for home in (1001, 1000, None):
        assert decide(1, -0.5, ticks, home)["forecast_pct"]["W"] == 1
    new = decide(-0.5, 1, ticks, 1001)["forecast_pct"]
    assert new["B"] == -0.5 and new["A"] == new["M"] == 1
    assert decide(-1, 1, [1020, 1000, 999], None)["flip"]
    assert not decide(1, None, ticks, 999)["roll"]
    assert not decide(1, 0, ticks, 999)["roll"]
    assert not decide(1, -1, [1000] * 3, 999)["flip"]


def windows() -> list[dict]:
    return [
        {
            "origin": f"2023-0{i}-12",
            "issued_on": f"2023-0{i}-16",
            "reference_month": f"2023-0{i - 1}",
            "label_ready": f"2023-{i + 7:02d}-16",
            "cities": {
                "北京": {
                    "ticks": [1001] * 4,
                    "newhome": [999] * 3,
                    "forecast_pct": {"I": 1, "N": -2 if i == 2 else 1},
                    "forecast_sign": {"N": -1 if i == 2 else 1},
                    "observed_pct": i,
                    "observed_sign": 1,
                }
            },
        }
        for i in (2, 3, 4)
    ]


def test_same_release_uses_current_target_and_no_recursive_carry() -> None:
    ws = windows()
    a, b, c = [w["cities"]["北京"] for w in replay(ws, None, "B")]
    assert not a["roll"] and not c["roll"]
    assert b["observed_pct"] == 3 and b["forecast_pct"]["W"] == -2
    later = ws[1]["cities"]["北京"]
    later["forecast_pct"]["N"] = 20
    later["forecast_sign"]["N"] = 1
    later["ticks"][-1] = 900
    later["newhome"][-1] = 1020
    later["observed_pct"] = -20
    later["observed_sign"] = -1
    assert (
        replay(ws[:2], None, "B")[1]["cities"]["北京"]["forecast_pct"]
        == b["forecast_pct"]
    )


def test_changed_price_or_late_update_is_not_comparable() -> None:
    ws = windows()
    ws[0]["cities"]["北京"]["ticks"][-1] = 999
    with pytest.raises(ValueError, match="changed resale"):
        replay(ws, None, "B")
    for field, value in (
        ("issued_on", "2023-03-12"),
        ("origin", "2023-01-12"),
        ("reference_month", "2022-12"),
    ):
        ws = windows()
        ws[0][field] = value
        with pytest.raises(ValueError, match="clock"):
            replay(ws, None, "B")
