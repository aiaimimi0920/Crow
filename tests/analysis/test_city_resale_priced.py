from scripts.analysis.city_resale_priced import decide, select, settle, sufficient


def test_select_excludes_group_before_choosing_nonoverlapping_months():
    records = [
        (t, [("x", 1, True, 1), ("y", 1, False, -1)]) for t in (0, 1, 6, 7, 10, 12)
    ]
    records.append((13, [("y", 1, True, -1)]))
    assert select(records, "y", None, True) == [(12, 1, 1), (6, 1, 1), (0, 1, 1)]
    assert select(records, "x", -1, True) == []
    q, h = decide(records, "y", 1, True)
    assert q["B"] and len(h) == 3


def test_equal_month_and_drop_best_not_number_of_rows():
    assert not sufficient([(12, 10, 10), (6, 1, 1), (0, -1, 1)])
    assert sufficient([(12, 1, 1), (6, 1, 1), (0, -2, 4)])
    q, _ = decide([], "x", 1, False)
    assert q["H"] and not q["B"] and not q["P"]


def test_settle_ignores_nontraining_and_noneligible_cities():
    c = {"record": [-1, True, []], "observed_sign": 1}
    w = {"cities": {"x": c, "y": c, "z": {"record": None}}}
    assert settle(
        w, {"x": "training", "y": "external", "z": "training"}, {"training"}
    ) == [("training", -1, True, 1)]
