import pytest

from scripts.analysis import city_resale_fundnews as model

FIRST = {
    "month": "2021-12",
    "issued": "2022-02-12",
    "target": "2022-08",
    "calls": {"x": 1},
}
NOW = dict(FIRST, month="2022-01", issued="2022-02-18", vote=-1)
CELL = {"rotation": (-1, -1, 0, 0), "votes": {"C": 1}}


@pytest.mark.parametrize(
    ("day", "expected"),
    [("12", ("not_new", 0, 0)), ("13", ("active", -1, 1)), ("18", ("absent", 0, 0))],
)
def test_strictly_between_call_dates(day, expected):
    assert (
        model.classify(FIRST, NOW, {"2022-01": ("2022-02-" + day,)}, CELL) == expected
    )


def test_rejects_misaligned_initial_information():
    for key, value in [
        ("month", "2022-02"),
        ("issued", FIRST["issued"]),
        ("calls", {}),
        ("target", "2022-09"),
    ]:
        with pytest.raises(ValueError, match="unmatched"):
            model.classify(FIRST, {**NOW, key: value}, {}, CELL)


def test_same_target_must_turn_and_current_prices_still_support_initial():
    f = {"A": -2, "N": -1, "D": -1, "C": 1}
    p = model.decide(f, 0.3, (1001, 998), 1, -1, -1)
    assert p["B"] == p["Y"] == p["P"] == 0.3 and p["R"] == p["H"] == -2
    p = model.decide(f, 0.3, (1000, 998), 1, 1, 1)
    assert p["B"] == -2 and p["Y"] == 0.3
    for v in (0, -1):
        assert model.decide(f, v, (1001, 998), -1, -1, -1)["B"] == -2


def test_old_signal_is_not_backfilled_by_current_vote():
    f = {"A": 1, "N": 1, "D": 1, "C": 1}
    p = model.decide(f, -2, (1001, 998), 0, -1, -1)
    assert p["B"] == p["Y"] == 1 and p["R"] == p["H"] == -1
