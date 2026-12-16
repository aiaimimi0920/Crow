from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_flip_support import features, roll
from src.analysis.six_month.contracts import add_months


def fixture():
    cal, ref = {}, {}
    ws = []
    for i in range(-5, 45):
        t = add_months(date(2017, 1, 1), i)
        m = add_months(t, -2)
        published = add_months(t, -1).replace(day=16)
        cal[m] = published, {"a": 99 if i == 44 else 101, "b": 100}
        ref[m] = published, dict.fromkeys(BASKET, 99)
        if i < 0:
            continue
        ws.append(
            {
                "origin": str(t.replace(day=12)),
                "issued_on": str(t.replace(day=12)),
                "reference_month": str(m)[:7],
                "target_month": str(add_months(t, 6))[:7],
                "label_ready": str(add_months(t, 7).replace(day=16)),
                "train_end": str(add_months(t, -3))[:7] if i > 8 else None,
                "cities": {
                    k: {
                        "forecast_pct": dict.fromkeys("UQTDZ", s),
                        "forecast_sign": {"Z": s},
                        "observed_sign": s,
                        "flip": False,
                        "risk": dict.fromkeys("BCSF", 0.2),
                    }
                    for k, s in (("a", -1), ("b", 1))
                },
            }
        )
    return cal, ref, ws


def test_support_signs_and_publication():
    cal, ref, ws = fixture()
    assert features(cal, ref, ws[-1])["a"][3:] == [1, -1, 1, 1]
    assert features(cal, ref, ws[-1])["b"][3:] == [0, 0, -1, -1]
    m = add_months(max(ref), -5)
    ref[m] = date(2029, 1, 1), ref[m][1]
    assert not features(cal, ref, ws[-1])
    assert roll(cal, ref, ws)[-1]["cities"]["a"]["risk"] is None


def test_only_mature_other_cities_and_complete_features():
    cal, ref, ws = fixture()
    v = roll(cal, ref, ws)[-1]["cities"]["a"]
    assert v["months"] == 36 and v["risk"]["B"] < 0.5
    for i, w in enumerate(ws):
        w["cities"]["a"]["observed_sign"] = 1
        if i >= 36:
            w["cities"]["b"]["observed_sign"] = -1
    assert roll(cal, ref, ws)[-1]["cities"]["a"] == v
    ws[35]["cities"]["b"]["observed_sign"] = -1
    assert roll(cal, ref, ws)[-1]["cities"]["a"]["risk"]["B"] > v["risk"]["B"]
    ref.pop(min(ref))
    assert roll(cal, ref, ws)[-1]["cities"]["a"]["risk"] is None
    ws[35]["label_ready"] = ws[-1]["issued_on"]
    with pytest.raises(ValueError, match="unpublished"):
        roll(cal, ref, ws)
