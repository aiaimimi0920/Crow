import pytest

from scripts.analysis import city_resale_funddiff as model


def test_replay_preserves_clock_and_base_panels(monkeypatch):
    def base(windows, clock, book, ids, train):
        assert book == ("clock data", "price panels")
        for t, a in zip(windows, (1, -2, 1), strict=True):
            yield {
                "origin": t,
                "cities": {"k": {"forecast_pct": dict.fromkeys("ANDU", a)}},
            }

    monkeypatch.setattr(model.prior, "replay", base)
    monkeypatch.setattr(model, "signal", lambda index, t: index[t])
    index = {t: (1, 1, 0, 0) for t in range(3)}
    book = ("clock data", ("price panels", index))
    rows = model.replay(range(3), range(3), book, {}, set())
    assert [w["cities"]["k"]["forecast_pct"]["B"] for w in rows] == [1, 1, 1]


def test_vintage_conflict_and_rounding_boundary():
    assert model.contrasts((120, 60, 160, 80), (200, 200)) == (-1, 1, 1, 0)
    assert model.contrasts((120, 60, 138, 80), (0, 0)) == (0, 0, 0, 0)
    assert model.contrasts((120, 60, 138, 80), (15, 14))[-1] == 0
    assert model.contrasts((120, 60, 138, 80), (1200, 0)) is None
    assert model.contrasts((120, 119, 138, 80), (0, 0)) is None
    with pytest.raises(ValueError, match="nonpositive"):
        model.bounds(10, -1000)


def test_same_day_is_excluded_and_no_cross_year_difference():
    info = {"reference_month": "2023-03", "issued_on": "2023-04-16"}
    rows = {
        m: ("2023-04-15", (x, x), (200, 200))
        for m, x in zip(
            ("2023-03", "2023-02", "2022-03", "2022-02"),
            (120, 60, 100, 50),
            strict=True,
        )
    }
    assert model.signal(rows, info) == (1, 1, 1, 0)
    assert model.signal(rows, dict(info, reference_month="2023-02")) is None
    assert model.signal(rows, dict(info, issued_on="2023-04-15")) is None
    rows.pop("2022-02")
    assert model.signal(rows, info) is None


def test_both_vintages_required_and_old_direction_only():
    f = {"A": 1, "N": 2, "D": 1}
    q = model.decide(f, -0.5, (-1, -1, 1, 0))
    assert q["B"] == q["R"] == -0.5 and q["H"] == 1
    assert model.decide(f, -2, (-1, -1, 1, -1))["B"] == -1
    assert model.decide(f, -2, (-1, 1, 1, 0))["B"] == 1
    assert model.decide(f, 1, (-1, -1, 1, 0))["B"] == 1
    assert model.decide(f, 0, (-1, -1, 1, 0))["B"] == 1
