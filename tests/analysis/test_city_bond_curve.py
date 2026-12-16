from datetime import date, timedelta

from scripts.analysis.city_bond_curve import predict, signals, snapshot


def test_never_take_same_day_or_fill_stale_data():
    days = [str(date(2021, 1, 1) + timedelta(days=i)) for i in range(85)]
    rates = {d: [300] * 9 for d in days}
    for d in days[63:84]:
        rates[d][2] = 290
        rates[d][5] = rates[d][7] = 305
    assert snapshot(rates, days, days[83]) is None
    x = snapshot(rates, days, days[84])
    assert x["latest"] == days[83] and x["prior"] == days[20]
    assert x["votes"]["B"] == 1 and x["votes"]["delay"] == 0
    rates[days[84]] = [900] * 9
    assert snapshot(rates, days, days[84]) == x
    assert snapshot(rates, days, "2021-06-01") is None


def test_robust_bp_boundary_and_two_long_tenors():
    assert signals([-1, 2, 2])["B"] == 0
    assert signals([-2, 1, 2])["B"] == 0
    assert signals([2, -2, -2])["B"] == -1
    assert signals([-2, 2, 0])["W"] == 0
    assert signals([-2, -2, 2])["W"] == 1


def test_only_reverse_when_local_disagrees():
    curve = {"votes": {**signals([3, -5, -3]), "daily": 0, "delay": 0}}
    assert predict(2, -1, curve)["forecast_pct"]["B"] == -1
    assert not predict(2, 1, curve)["flip"]
    assert not predict(-2, 1, curve)["flip"]
    assert not predict(2, 0, curve)["flip"]
    assert not predict(2, -1, None)["flip"]
