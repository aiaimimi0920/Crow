import pytest

from scripts.analysis.city_resale_zoneflip import attach, estimates, vector
from scripts.analysis.city_resale_zonepace import Pool


def test_filter_before_fitting_and_keep_original_vector():
    v = [1, 1, 0, 1] + [0] * 16
    assert vector(None) is None and vector(vector(v)) is None
    assert v[3] == 1
    model = Pool()
    for _ in range(35):
        model.add([(vector(v), [0, 1])])
    assert estimates(model, v, {"S": [0.2, 0]}) is None
    model.add([(vector(v), [1, -1])] * 10)
    with pytest.raises(ValueError, match="full pool"):
        estimates(model, v, None)
    est = estimates(model, v, {"S": [0.75, 0]})
    assert est["I"] == pytest.approx([1 / 36, 34 / 36])
    assert est["T"] == [0.75, 0]


def test_no_full_pool_action_until_both_ready():
    c = {
        "forecast_pct": {"X": 1, "U": 1},
        "vector": [1, 1, 0, 1] + [0] * 16,
        "est": {"S": [0.25, 1]},
    }
    model = Pool()
    assert attach(c, model)["forecast_pct"]["T"] == 1
    for _ in range(36):
        model.add([(vector(c["vector"]), [1, -1])])
    z = attach(c, model)["forecast_pct"]
    assert z["T"] == -0.5 and z["S"] == z["I"] == 1
    assert attach({**c, "vector": None}, model)["forecast_pct"]["T"] == 1
