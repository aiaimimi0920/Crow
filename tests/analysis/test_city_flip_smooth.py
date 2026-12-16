from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_flip_smooth import fit, roll
from src.analysis.six_month.contracts import add_months


def test_intercept_regularization_and_uninformative_column():
    x = np.array([[1.0, 0.0]] * 6)
    y = np.ones(6)
    beta = fit(x, y, np.ones(6))
    assert beta[0] == pytest.approx(np.log(7))
    assert beta[1] == 0


def test_prediction_excludes_own_and_recent_outcomes():
    def cell():
        return {
            "forecast_pct": dict.fromkeys("UQTDZ", 1),
            "forecast_sign": {"Z": 1},
            "flip": False,
            "observed_sign": 1,
            "risk": None,
            "months": 0,
        }

    ws: list[dict] = []
    for i in range(45):
        t = add_months(date(2017, 1, 1), i)
        ws.append(
            {
                "origin": str(t.replace(day=12)),
                "issued_on": str(t.replace(day=12)),
                "reference_month": str(add_months(t, -2))[:7],
                "target_month": str(add_months(t, 6))[:7],
                "label_ready": str(add_months(t, 7).replace(day=16)),
                "train_end": str(add_months(t, -3))[:7] if i > 8 else None,
                "cities": {"a": cell(), "b": cell()},
            }
        )
    for c in ws[-1]["cities"].values():
        c.update(months=36, risk=dict.fromkeys("BCSF", 0.1))
    v = roll(ws)[-1]["cities"]["a"]
    for i, w in enumerate(ws):
        w["cities"]["a"]["observed_sign"] = -1
        if i >= 36:
            w["cities"]["b"]["observed_sign"] = -1
    assert roll(ws)[-1]["cities"]["a"] == v
    ws[35]["cities"]["b"]["observed_sign"] = -1
    assert roll(ws)[-1]["cities"]["a"]["risk"]["B"] > v["risk"]["B"]
    ws[35]["label_ready"] = ws[-1]["issued_on"]
    with pytest.raises(ValueError, match="unpublished"):
        roll(ws)
