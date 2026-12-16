from copy import deepcopy
from datetime import date
from math import exp, expm1

import pytest

from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from scripts.analysis.city_season import predict, profile, reconcile, residuals
from scripts.analysis.city_season_metrics import evaluate, risk
from scripts.analysis.run_city_season import current
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2022, 12, 12)
UPDATE = date(2022, 12, 16)


def _panel():
    output = []
    for i in range(-65, 8):
        month = add_months(DAY.replace(day=1), i)
        pub = add_months(month, 1).replace(day=16)
        seasonal = {3: 0.012, 8: -0.012}.get(month.month, 0)
        values = {city: 100 * exp(0.001 + seasonal) for city in TRAIN_CITIES}
        output.append(Bulletin(Release(month, date(2026, 12, 12), values, False), pub))
    return output


def test_complete_cycles_have_exact_calendar_effects_without_bridge():
    rows = _panel()
    initial = predict(rows, DAY, DAY, "publication_proxy")
    assert initial["cycles"] == 4 and initial["training_end"] == "2022-07"
    c = initial["cities"]["北京"]
    assert c["input_season_log"] == pytest.approx(-0.012)
    assert c["target_season_log"] == pytest.approx(0.012)
    assert c["forecast_pct"]["initial"] == pytest.approx(100 * expm1(-0.009))
    assert c["forecast_pct"]["candidate"] == pytest.approx(100 * expm1(0.015))
    assert c["conflict"]
    revised = predict(rows, DAY, UPDATE, "publication_proxy")
    assert revised["last_observation"] == "2022-11"
    assert revised["cities"]["北京"]["input_season_log"] == pytest.approx(0)
    assert revised["cities"]["北京"]["target_season_log"] == pytest.approx(0.012)
    assert revised["target_month"] == initial["target_month"] == "2023-06"


def test_not_enough_cycles_is_unchanged_forecast():
    rows = _panel()
    before = predict(rows[14:], DAY, DAY, "publication_proxy")
    assert not before["cycles"]
    c = before["cities"]["武汉"]
    assert c["forecast_pct"]["initial"] == c["forecast_pct"]["candidate"]
    assert c["input_season_log"] is None
    assert predict(rows[13:], DAY, DAY, "publication_proxy")["cycles"] == 3


def test_missing_month_and_wrong_schedule_rejected():
    rows = _panel()
    with pytest.raises(ValueError, match="nonconsecutive"):
        predict(rows[:10] + rows[11:], DAY, DAY, "publication_proxy")
    with pytest.raises(ValueError, match="revision"):
        predict(rows, DAY, UPDATE.replace(day=17), "publication_proxy")
    with pytest.raises(ValueError, match="visible history"):
        predict(rows, DAY, DAY, "retrieval")


def test_only_peers_and_no_last_three_in_profile():
    rows = _panel()
    before = predict(rows, DAY, DAY, "publication_proxy")
    for row in rows:
        if row.release.month < date(2022, 8, 1):
            row.release.indices["武汉"] = 101
        else:
            row.release.indices["宜昌"] = 98
    after = predict(rows, DAY, DAY, "publication_proxy")
    assert before["cities"]["武汉"] == after["cities"]["武汉"]
    assert sum(profile(residuals(rows), "武汉").values()) == pytest.approx(0)


def test_invisible_months_never_affect_estimate():
    rows = _panel()
    before = predict(rows, DAY, DAY, "publication_proxy")
    for row in rows:
        if row.published > DAY:
            row.release.indices.update(dict.fromkeys(TRAIN_CITIES, 90.0))
    assert predict(rows, DAY, DAY, "publication_proxy") == before


def test_future_label_only_attached_after_prediction():
    new = predict(_panel(), DAY, DAY, "publication_proxy")
    old = deepcopy(new)
    for c in old["cities"].values():
        c.update(observed_pct=1.0, observed_sign=1)
        for k in ("forecast_pct", "forecast_sign"):
            c[k]["candidate"] = c[k]["pivot"]
            c[k]["resale_only"] = c[k]["pivot"]
    output = reconcile(deepcopy(new), old)
    assert evaluate([output], False)["ready"]["overall"]["net"] == 4
    with pytest.raises(ValueError, match="label status"):
        reconcile(deepcopy(new), old, forward=True)
    old["cities"]["温州"]["forecast_pct"]["initial"] = 2
    with pytest.raises(ValueError, match="baseline"):
        reconcile(deepcopy(new), old)


def test_no_backdating_or_scoring_forward():
    with pytest.raises(ValueError, match="unscored"):
        current(_panel(), {"clock": "publication_proxy", "accuracy": None})
    assert evaluate([], False)["all"]["overall"]["initial"]["hit_rate"] is None


def test_risk_requires_two_groups_and_strict_increase():
    error = {"conflict": True, "forecast_sign": {"initial": 1}, "observed_sign": -1}
    other = {**error, "conflict": False}
    assert not risk([error])["higher"]
    assert not risk([error, other])["higher"]
    assert risk([error, {**other, "observed_sign": 1}])["higher"]
