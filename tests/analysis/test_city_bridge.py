from copy import deepcopy
from datetime import date

import pytest

from scripts.analysis.run_city_bridge import (
    ALL,
    BANDS,
    EXTENSION,
    OLD,
    SEAM,
    SEGMENTS,
    STAGES,
    check,
    decision,
    months,
    partition,
    rebuild,
)
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


def _panel():
    sources = []
    for lo, hi in SEGMENTS:
        for origin in months(lo, 160):
            if origin[:7] > hi:
                break
            month = date.fromisoformat(origin).replace(day=1)
            sources.append(
                {
                    "observation_month": origin[:7],
                    "input_available_at": "2026-12-12T12:00:00+08:00",
                    "public_by_day": str(add_months(month, 1).replace(day=16)),
                    "bands": {BANDS[0]: dict.fromkeys(TRAIN_CITIES, 100.1)},
                }
            )
    return sources


def test_seam_preserves_calendar_and_totals():
    ws = rebuild(_panel(), BANDS[0], "publication_proxy")
    assert len(set(ALL)) == 134
    assert len(EXTENSION) == 6 and len(SEAM) == 13
    for stage, rows in ws.items():
        check(rows, [w for w in rows if w["origin"] in OLD], rows, "publication_proxy")
        report = partition(rows)
        assert [
            report[k]["overall"]["n"]
            for k in ("earlier", "seam", "additional", "old", "all")
        ] == [24, 52, 76, 460, 536]
        sample = next(w for w in rows if w["origin"] == "2019-11-12")
        assert sample["target_month"] == "2020-05"
        assert sample["last_observation"] == (
            "2019-09" if stage == "initial" else "2019-10"
        )
        assert sample["issued_on"] == (
            "2019-11-12" if stage == "initial" else "2019-11-16"
        )


def test_same_target_future_change_cannot_reach_inputs():
    def first(src):
        return {
            stage: next(w for w in rows if w["origin"] == "2019-11-12")
            for stage, rows in rebuild(src, BANDS[0], "publication_proxy").items()
        }

    sources = _panel()
    before = first(sources)
    for s in sources:
        if s["observation_month"] >= "2019-12":
            s["bands"][BANDS[0]]["武汉"] = 99
    after = first(sources)
    for stage in STAGES:
        a, b = [x[stage]["cities"]["武汉"] for x in (before, after)]
        assert a["forecast_pct"] == b["forecast_pct"]
        assert a["observed_sign"] == 1 and b["observed_sign"] == -1


def test_missing_month_not_bridged():
    for m in ("2013-01", "2019-12", "2026-10"):
        with pytest.raises(ValueError, match="boundary|nonconsecutive"):
            rebuild(
                [s for s in _panel() if s["observation_month"] != m],
                BANDS[0],
                "publication_proxy",
            )


def test_retrieval_never_backdated():
    assert rebuild(_panel(), BANDS[0], "retrieval") == {"initial": [], "revision": []}
    with pytest.raises(ValueError, match="retrieval"):
        check([], [], [{}], "retrieval")


def test_calendar_or_prior_drift_fails_closed():
    rows = rebuild(_panel(), BANDS[0], "publication_proxy")["revision"]
    old = [w for w in rows if w["origin"] in OLD]
    with pytest.raises(ValueError, match="previously"):
        check(rows, old[:-1], rows, "publication_proxy")
    control = deepcopy(rows)
    control[0]["issued_on"] = control[0]["origin"]
    with pytest.raises(ValueError, match="clocks"):
        check(rows, old, control, "publication_proxy")
    with pytest.raises(ValueError, match="calendar"):
        check(rows[1:], old, control, "publication_proxy")


@pytest.mark.parametrize(
    "change",
    [{"net": 0}, {"mae_delta_pp": 0.001}, {"candidate": {"directional_n": 75}}],
)
def test_two_bands_must_clear_all_checks_on_both_clocks(change):
    def group():
        return {
            "additional": {
                "overall": {
                    "net": 1,
                    "mae_delta_pp": 0.0,
                    "initial": {"directional_n": 76},
                    "candidate": {"directional_n": 76},
                }
            }
        }

    sizes = {b: {stage: group() for stage in STAGES} for b in BANDS}
    for b in BANDS[:2]:
        sizes[b]["revision"]["additional"]["overall"].update(change)
        assert decision(sizes)["replicated"] == (b == BANDS[0])
