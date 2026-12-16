import pytest

from scripts.analysis.city_resale_alignedflow import classify, reconcile, split


def test_separate_same_from_stale_and_missing():
    f = {"D": -1, "N": -1, "C": 2, "Y": -1}
    now = classify(["2023-02", "2023-03"], "2023-03")
    old = classify(["2023-02", "2023-03"], "2023-04")
    assert split(f, now)["B"] == 2 and split(f, now)["H"] == 0.5
    assert split(f, old)["A"] == 2 and split(f, old)["B"] == -1
    assert classify(None, "2023-04") == "missing"
    with pytest.raises(ValueError, match="unmatched"):
        split(f, "missing")


def test_price_month_is_shared_but_label_moves():
    initial = [["2013-03", "a", "same", 1, 1], ["2013-04", "a", "same", 1, -1]]
    revision = [
        ["2013-04", "a", "same", 1, 1],
        ["2013-04", "b", "older", -1, -1],
        ["2026-03", "a", "same", -1, 1],
    ]
    z = reconcile(initial, revision, "B")
    assert z == {
        "same": {"n": 1, "revision_net": 1, "initial_net": -1, "changed_result": 1}
    }
    assert reconcile(initial, revision, "C")["revision_only"]["n"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        reconcile(initial * 2, revision, "B")
