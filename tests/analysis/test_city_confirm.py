"""Same-observation alignment, strict dates, missing signals and unchanged coverage."""

from copy import deepcopy
from datetime import date

import pytest

from scripts.analysis.city_confirm import (
    attach,
    breakdown,
    gates,
    paired_months,
    predict,
)
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from src.analysis.six_month.contracts import TRAIN_CITIES


@pytest.mark.parametrize(
    "base,secondary,new,candidate",
    [
        (2, 99.9, 99.8, -1),
        (-2, 100.1, 100.2, 1),
        (2, 99, 100, 2),
        (2, 100, 99, 2),
        (2, 99, 101, 2),
        (2, 101, 99, 2),
        (0, 101, 102, 0),
        (2, 99, None, 2),
    ],
)
def test_only_strict_joint_turn_changes_forecast(base, secondary, new, candidate):
    c = predict(base, 0, secondary, new)
    assert c["forecast_pct"]["candidate"] == candidate
    assert c["forecast_pct"]["shrink"] == abs(candidate) * (1 if base >= 0 else -1)
    assert c["confirmed"] == (base != candidate)
    assert c["forecast_pct"]["resale_only"] == (
        -base / 2 if base * (secondary - 100) < 0 else base
    )


def bulletin(value, *, month=10, day=12, pub=16):
    return Bulletin(
        Release(
            date(2026, month, 1),
            date(2026, 12, day),
            dict.fromkeys(TRAIN_CITIES, value),
            False,
        ),
        date(2026, 11, pub),
    )


def window():
    return {
        "origin": "2026-12-12",
        "target_month": "2027-06",
        "last_observation": "2026-10",
        "status": "paired",
        "cities": {
            k: {
                "observed_sign": 1 if i == 0 else -1,
                "observed_pct": 1 if i == 0 else -1,
                "forecast_pct": {"local": 2, "half_guard": 0},
            }
            for i, k in enumerate(TRAIN_CITIES)
        },
    }


def test_no_carry_forward_or_future_new_homes_and_no_lookahead():
    w = window()
    original = deepcopy(w)
    baseline = [bulletin(99, month=9), bulletin(99)]
    available = [bulletin(99, month=9), bulletin(99, day=13)]
    out = attach([w], baseline, available, "retrieval")[0]
    assert w == original and not out["new_available"]
    assert out["cities"]["北京"]["forecast_pct"]["candidate"] == 2
    proxy = attach([w], baseline, available, "publication_proxy")[0]
    assert proxy["new_available"]
    assert proxy["cities"]["北京"]["forecast_pct"]["candidate"] == -1
    assert not paired_months([out], [proxy])
    assert paired_months([proxy], [proxy]) == {"2026-12"}
    for c in w["cities"].values():
        c.update(observed_sign=None, observed_pct=None)
    w["status"] = "target_unavailable"
    today = attach([w], baseline, available, "publication_proxy")[0]
    assert (
        today["cities"]["北京"]["forecast_pct"]
        == proxy["cities"]["北京"]["forecast_pct"]
    )
    assert today["cities"]["北京"]["observed_sign"] is None


def test_reject_inconsistent_bulletins_and_targets():
    w = window()
    old = [bulletin(99)]
    with pytest.raises(ValueError, match="duplicate"):
        attach([w], old, old * 2, "retrieval")
    with pytest.raises(ValueError, match="same bulletin"):
        attach([w], old, [bulletin(99, pub=17)], "retrieval")
    with pytest.raises(ValueError, match="invisible"):
        attach([w], [bulletin(99, day=13)], old, "retrieval")
    with pytest.raises(ValueError, match="schedule"):
        paired_months([w], [{**w, "origin": "2027-01-01"}])
    other = window()
    other["cities"]["武汉"]["observed_pct"] = 2
    with pytest.raises(ValueError, match="targets"):
        paired_months([w], [other])


def test_common_months_keep_all_cities_controls_and_exclusion_gates():
    old = [bulletin(99)]
    ws = attach([window()], old, old, "retrieval")
    stats = breakdown(ws, {"2026-12"})
    assert stats["common"]["confirmed"] == {"n": 4, "errors": 3, "error_rate": 0.75}
    assert stats["common"]["unconfirmed"]["error_rate"] is None
    assert stats["common"]["overall"]["net"] == 2
    assert stats["common"]["overall"]["candidate"]["directional_n"] == 4
    result = gates(stats, stats)
    assert not result["eligible_for_forward_comparison"]
    assert not any(
        result["checks"][k]
        for k in ("both_segments", "exclude_year", "beats_resale_only")
    )
    empty = breakdown([{"status": "no_index_visible"}], set())
    assert empty["all"]["overall"]["candidate"]["hit_rate"] is None
    assert not gates(empty, empty)["eligible_for_forward_comparison"]
