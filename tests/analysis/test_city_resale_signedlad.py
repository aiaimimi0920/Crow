from collections import defaultdict

from scripts.analysis.city_resale_signedlad import Slope, bucket, calibrate, train


def test_equal_month_and_lower_median():
    model = Slope()
    for _ in range(18):
        model.add([(-2, -3)])
        model.add([(2, 1)] * 8)
    assert model.get() == 0.5
    model.add([(-2, -3)])
    assert model.get() == 1.5
    assert [bucket(v) for v in (0.2, -0.3, 1, 3)] == [0, 1, 2, 3]


def test_fractional_month_weights_do_not_break_exact_ties():
    model = Slope()
    for _ in range(18):
        model.add([(1.0, 0.7)] * 5)
        model.add([(1.0, 1.8)])
    assert model.get() == 0.7
    model.add([(1.0, 1.8)])
    assert model.get() == 1.8


def test_exclude_subject_and_protected_labels():
    h = {g: defaultdict(Slope) for g in ("fresh", "primary")}
    c = {"forecast_pct": {"A": -1}, "observed_pct": -4, "pivot": False}
    batch = {"a": c, "b": {"forecast_pct": {"A": 1}, "pivot": True}}
    for _ in range(36):
        train(batch, h, {"a": "fresh", "b": "primary"}, {"fresh"})
    assert not h["fresh"]
    f, state = calibrate(-1, -1, False, h["primary"])
    assert state["S"] == (36, 2.0) and f["H"] == -1 and f["F"] == -2 and f["T"] == -1


def test_keep_prior_corrections_and_cold_start():
    for a, x, pivot in [(2, -1, True), (1, 1, None), (0, 0, False)]:
        f, state = calibrate(a, x, pivot, {})
        assert set(f.values()) == {x} and state is None
    f, state = calibrate(2, 2, True, defaultdict(Slope))
    assert set(f.values()) == {2} and state["S"] == (0, 1.0)
