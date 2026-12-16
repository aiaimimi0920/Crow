from math import log

import pytest

from scripts.analysis.run_city_down_risk import (
    broad,
    estimate,
    fit,
    issue,
    metrics,
    window,
)


def make(n: int) -> dict:
    return {"cities": {str(i): {"unanimous": i < n, "tier": i % 3} for i in range(52)}}


def test_clock_skips_same_day_and_counts_empty_months() -> None:
    past = [{"label_ready": f"{y:04d}-01-01"} for y in range(1960, 2000)]
    assert window(past, "1998-01-01") == past[2:38]
    with pytest.raises(ValueError, match="clock"):
        window(past, "1995-01-01")
    with pytest.raises(ValueError, match="clock"):
        window(past[::-1], "1998-01-01")


def test_only_mature_other_group_labels_and_current_unlabeled_breadth() -> None:
    groups = {str(k): "a" if k < 5 else "b" for k in range(52)}
    w = make(26)
    assert not broad(w) and broad(make(27))
    for k in range(5, 26):
        w["cities"][str(k)]["observed_sign"] = 1 if k == 6 else -1
    w["cities"]["5"]["tier"] = -1
    counts = fit([w], groups, "a", False)
    assert counts["U"] == counts["R"] == [1, 21]
    assert counts["B0"] == [1, 7] and counts["B2"] == [0, 6]
    assert fit([w], groups, "a", True)["R"] == [0, 0]
    with pytest.raises(ValueError, match="breadth"):
        broad({"cities": {}})


def test_backoff_and_jeffreys_prior() -> None:
    counts = fit([], {}, "a", True)
    assert set(estimate(counts, 2).values()) == {0.5}
    counts["U"] = [1, 4]
    counts["R"] = [0, 2]
    counts["S1"] = [1, 1]
    result = estimate(counts, 1)
    assert result["U"] == 0.3
    assert result["B"] == result["R"] == pytest.approx(0.3 * 52 / 54)
    assert result["S"] == pytest.approx((1 + 12 * 0.3) / 13)
    with pytest.raises(ValueError, match="tier"):
        estimate(counts, -1)


def test_issue_ignores_future_outcome_and_heldout_panel() -> None:
    groups = {str(k): str(k % 2) for k in range(52)}
    now = make(28)
    now.update(issued_on="2025-01-17", origin="2025-01-12", edition="census")
    past = []
    for j in range(36):
        w = make(28)
        w.update(
            origin=f"{2019 + j // 12}-{j % 12 + 1:02d}-12",
            label_ready=f"{2020 + j // 12}-{j % 12 + 1:02d}-17",
        )
        for c in w["cities"].values():
            c["observed_sign"] = -1
        past.append(w)
    first = issue(now, past, groups)
    for w in past:
        for k, c in w["cities"].items():
            if groups[k] == "0":
                c["observed_sign"] = 1
    again = issue(now, [*past, {"label_ready": now["issued_on"]}], groups)
    assert first["prob"]["0"] == again["prob"]["0"]
    assert first["prob"]["1"]["B"] < again["prob"]["1"]["B"]
    assert "28" not in first["prob"]


def test_loss_is_per_row_and_flat_is_not_a_rebound() -> None:
    rows = [({"B": 0.5}, 1), ({"B": 0.1}, 0)]
    g = metrics(rows, "B")
    assert g["brier"] == pytest.approx(0.13) and g["log_loss"] == pytest.approx(
        -log(0.45) / 2
    )
    assert g["over_half"] == 0 and metrics([], "B") == {"n": 0}
