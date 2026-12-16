from datetime import date

import pytest

from scripts.analysis.city_resale_dipphase import auc, features, fit, model_at, predict


def test_leave_self_out_of_market():
    data = {"A": [1000, 1001, 1002, 1004, 1003, 998], "B": [1001] * 6, "C": [999] * 6}
    assert features(data, "A", set(data)) == pytest.approx(
        [1, -0.4, 0.6, 0.6, 0.4, 0, 0.5, 0]
    )
    with pytest.raises(ValueError, match="empty donors"):
        features(data, "A", {"A"})


def test_minimum_and_unpenalized_intercept():
    samples = [
        (date(2018, i, 1), [1, 0], j < 2) for i in range(1, 13) for j in range(5)
    ]
    assert fit(samples[:-1]) is None
    assert fit(samples[:55] * 2) is None
    assert fit(samples)["beta"] == pytest.approx([0.4, 0])
    models = {
        a: {"beta": [v], "base": 0.4}
        for a, v in zip("PBC", [1.5, 0.5, 0.75], strict=True)
    }
    p, flags = predict(models, [1])
    assert flags == "PCD" and p["P"]["prob"] == 1
    assert auc([(0.1, True), (0.1, False), (0.2, True)]) == 0.75
    assert auc([(0.1, True)]) is None


def test_maturity_and_cutoff():
    jan = date(2018, 1, 1)
    feb = date(2018, 2, 1)
    cal = {jan: (jan, {"A": 999}), feb: (feb, {"A": 1003})}
    archive = {jan: [("A", [1])]}
    assert model_at(cal, archive, feb, 1) == {"P": None, "B": None, "C": None}
    with pytest.raises(ValueError, match="non-past"):
        model_at(cal, archive, jan, 2)
    cal[feb] = (date(2019, 1, 1), {"A": 1003})
    cal[date(2018, 3, 1)] = (date(2018, 3, 1), {})
    with pytest.raises(ValueError, match="late short"):
        model_at(cal, archive, date(2018, 3, 1), 1)
