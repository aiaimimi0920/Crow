from datetime import date

import numpy as np
import pytest

from scripts.analysis import city_resale_identity as model
from src.analysis.six_month.contracts import add_months


def clocks(gap):
    for i in range(50):
        t = add_months(date(2015, 1, 1), i)
        yield {
            "origin": str(t.replace(day=12)),
            "reference_month": str(add_months(t, -gap))[:7],
            "issued_on": str(t.replace(day=12 if gap == 2 else 18)),
            "target_month": str(add_months(t, 6))[:7],
            "label_ready": str(add_months(t, 7).replace(day=18)),
        }


@pytest.mark.parametrize("gap", [1, 2])
def test_strict_outcome_month_and_publication(gap):
    schedule = list(clocks(gap))
    assert list(model.histories(schedule)) == [max(0, i - gap - 6) for i in range(50)]
    schedule[0]["label_ready"] = schedule[gap + 7]["issued_on"]
    with pytest.raises(ValueError, match="unpublished"):
        list(model.histories(schedule))


def test_unpublished_feature():
    cal = {
        date(2022, i, 1): {
            "public_by_day": str(date(2022, i + 1, 19)),
            "ticks": {"a": [1000 + i]},
        }
        for i in range(1, 4)
    }
    with pytest.raises(ValueError, match="unpublished"):
        model.tape(cal, ["a"], date(2022, 3, 1), "2022-04-18")
    np.testing.assert_array_equal(
        model.tape(cal, ["a"], date(2022, 3, 1), "2022-04-19"), [[1], [1]]
    )


def test_center_preserves_breadth():
    common, z = model.design(
        np.ones((2, 2)), np.array([[1, -1, 1, 0], [1, 1, 0, 0]]), [-1, 0]
    )
    np.testing.assert_allclose(common[:, 4:], [[0.25, 0.5]] * 2)
    np.testing.assert_allclose(z.sum(axis=1), 0)
    assert z[0, 0] == 0.375


def test_rotation_and_no_cross_target_label():
    rng = np.random.default_rng(42)
    x = rng.normal(size=(45, 2, 6))
    z = rng.normal(size=(45, 2, 5))
    y = rng.choice([-1, 1], (2, 36))
    preds = model.predict(x, z, y)
    y[1] *= -1
    z[36:-1] *= 17
    x[36:-1] *= 17
    again = model.predict(x, z, y)
    for k in preds:
        np.testing.assert_allclose(again[k][0], preds[k][0])
    z[-1] = np.roll(z[-1], 1, axis=1)
    other = model.predict(x, z, y)
    assert other["B"][0] == pytest.approx(preds["rot"][0, 1])
    assert other["D"][0] == pytest.approx(preds["D"][0])


def test_constant_market_no_identity():
    x = np.ones((44, 1, 6))
    scores = model.predict(x, np.zeros((44, 2, 4)), np.ones((1, 36)))
    for a in "BFLQ":
        np.testing.assert_allclose(scores[a], scores["D"])


def test_intervention_preserves_zero_and_separates_common():
    scores = dict.fromkeys(model.FITS, -1)
    assert set(model.decide(0, scores).values()) == {0}
    assert model.decide(2, scores)["C"] == 2
    scores["D"] = 0
    assert model.decide(2, scores)["C"] == -1
