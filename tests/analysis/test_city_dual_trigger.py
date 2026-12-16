import pytest

from scripts.analysis.run_city_dual_trigger import combine, project, separate


def call(t, s):
    old = dict.fromkeys("UFAQ", 2)
    return combine({**old, "M": t}, {**old, "B": s})


@pytest.mark.parametrize(
    ("a", "b", "label", "union", "both", "unique"),
    [
        (2, 2, "", 2, 2, 2),
        (-1, 2, "T", -1, 2, -1),
        (2, -1, "S", -1, 2, -1),
        (-1, -1, "TS", -1, -1, 2),
    ],
)
def test_unique_and_coincident_amendments(a, b, label, union, both, unique):
    result = call(a, b)
    assert result["active"] == label
    assert [result["forecast_pct"][k] for k in "BMN"] == [union, both, unique]


def test_cross_origin_or_changed_base_is_rejected():
    with pytest.raises(ValueError, match="misaligned"):
        project(
            {"origin": "2024-01-12", "cities": {}},
            {"origin": "2024-02-12", "cities": {}},
        )
    with pytest.raises(ValueError, match="unexpected"):
        call(1, -1)
    old = dict.fromkeys("UFAQ", 2)
    with pytest.raises(ValueError, match="unmatched"):
        combine(old, {**old, "U": 1})


def test_episodes_are_transitive_but_exact_six_month_gap_is_separate():
    rows = []
    for day, sign in [
        ("2023-01", 1),
        ("2023-06", -1),
        ("2023-11", -1),
        ("2024-05", -1),
    ]:
        c = {**call(-1, -1), "observed_sign": sign, "observed_pct": sign}
        rows.append({"origin": day + "-12", "cities": {"a": c}})
    report = separate(rows)
    assert [len(g["origins"]) for g in report["episodes"]] == [3, 1]
    assert [g["omit_net"] for g in report["episodes"]] == [1, 1]
    assert [g["net"] for g in report["phases"]] == [-1, 0, 0, 0, 2, 1]
    assert report["source"]["TS"]["n"] == 4
