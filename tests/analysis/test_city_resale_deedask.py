"""Keep catalog definitions, publication dates and corrections separate."""

import pytest

from scripts.analysis.city_resale_deedask import (
    change,
    decide,
    load,
    signals,
    snapshot,
    validate,
)


def test_late_edition():
    data = load()
    t = "2024-08-12"
    assert not snapshot(data, t, t) and not snapshot(data, t, "2024-08-13")
    assert signals(snapshot(data, t, "2024-08-14")) == (-1, 1, 1)


def test_disagreement_and_two_month_price():
    t = "2024-05-12"
    q = snapshot(load(), t, t)
    assert q["ask"] is None and q["level"] == -1
    assert signals(q) == (0, -1, 1)
    f = decide(-3, 2, q, {}, q)
    assert f["D"] == f["R"] == f["P"] == 2 and f["Z"] == -1


def test_rounding_checks():
    assert change("1", "203", "200")["status"] == "matched"
    assert change("1.0", "203", "200")["status"] == "different"
    assert change("-14", "1765", "1979")["sign"] == -1
    assert change("-14", "1765", "1979")["status"] == "different"
    assert change("1", "99", "100")["sign"] == 0


def test_withdraw_only_an_upgrade():
    q = {"contracts": {"sign": 1}, "units": {"sign": -1}, "ask": -1}
    f = decide(-2, 1, q, {}, q)
    assert f["P"] == -2 and f["R"] == -0.5 and f["V"] == f["A"] == f["T"] == 1
    assert decide(-2, 1, q, q, q)["T"] == -2
    assert decide(1, 1, q, q, q)["P"] == 1
    assert decide(-1, -1, q, q, q)["P"] == -1


@pytest.mark.parametrize(
    "volume,sign,text",
    [("", "1", ""), ("3", "-1", "3套环比上涨1%"), ("4", "1", "3套环比上涨1%")],
)
def test_bad_quote(volume, sign, text):
    with pytest.raises(ValueError):
        validate(volume, sign, text)
