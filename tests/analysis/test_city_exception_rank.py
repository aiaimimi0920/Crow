from datetime import date
from itertools import combinations

import numpy as np
import pytest

from scripts.analysis.city_exception_rank import Fit, project, ranks, replay
from scripts.analysis.city_exception_score import breakdown, rank_summary
from src.analysis.six_month.contracts import add_months


def test_pair_scatter_is_mean_of_pair_differences():
    fit = Fit()
    x = np.arange(36).reshape(4, 9) / 36
    active = {k: (1, z.tolist()) for k, z in enumerate(x)}
    y = [1, -1, 0, 1]
    row = {
        "origin": "2020-02-12",
        "cities": {k: {"observed_sign": v} for k, v in enumerate(y)},
    }
    fit.update(row, active, {1: [0] * 8}, {1: list(active)}, "2020-09-10")
    u = np.column_stack((x, [0, 1, 0.5, 0]))
    want = np.mean([np.outer(a - b, a - b) for a, b in combinations(u, 2)], axis=0)
    assert np.allclose(fit.pairs, want)
    assert fit.level[-1, 0] == 0.375


def fixture():
    groups = {"甲": "test", "乙": "test", "丙": "donor", "丁": "donor", "戊": "donor"}
    first = date(2017, 1, 1)

    def cal(keys):
        return {
            add_months(first, i): {
                "public_by_day": str(add_months(first, i + 1)),
                "ticks": {k: [1000 + j, 1010 + j] for j, k in enumerate(keys)},
            }
            for i in range(-7, 35)
        }

    local = cal(groups)
    ref = cal(["外", "参", "组", "别", "另"])
    rows = []
    clock = {}
    for i in range(32):
        m = add_months(first, i)
        t = str(m.replace(day=12))
        clock[t] = {
            "reference_month": str(add_months(m, -1))[:7],
            "issued_on": t,
            "label_ready": str(add_months(m, 7).replace(day=12)),
        }
        cells = {
            k: {
                "forecast_pct": {"N": 1, "U": 1},
                "observed_sign": -1 if k == "丙" else 1,
            }
            for k in groups
        }
        rows.append({"origin": t, "cities": cells})
    return rows, clock, groups, (local, local), (ref, ref), {"test", "donor"}


def test_maturity_no_same_day_or_target_group_and_no_future_use():
    args = fixture()
    rows = args[0]
    _, hist = replay(*args)
    assert hist[-2]["fits"]["test"]["months"] == 23
    assert not hist[-2]["scores"]
    assert hist[-1]["fits"]["test"]["months"] == 24
    assert hist[-1]["fits"]["test"]["donors"] == {1: ["丙", "丁", "戊"]}
    assert hist[-1]["scores"]["甲"]["D"] == pytest.approx(1 / 3)
    rows[0]["cities"]["甲"]["observed_sign"] = -1
    rows[24]["cities"]["丁"]["observed_sign"] = -1
    rows[31]["cities"]["丙"]["observed_sign"] = 1
    assert replay(*args)[1][-1]["scores"]["甲"] == hist[-1]["scores"]["甲"]
    rows[23]["cities"]["丁"]["observed_sign"] = -1
    assert replay(*args)[1][-1]["scores"]["甲"]["D"] > hist[-1]["scores"]["甲"]["D"]


def test_reduced_excludes_all_newhome_fields():
    args = fixture()
    local, ref = args[3][0], args[4][0]
    prev = replay(*args)[1][-1]["scores"]
    for book in (local, ref):
        for r in book.values():
            r["ticks"] = {k: [980, 970] for k in r["ticks"]}
    # Replace only the resale inputs with the original fixture.
    clean = fixture()
    updated = replay(*args[:3], (clean[3][0], local), (clean[4][0], ref), args[-1])[1][
        -1
    ]["scores"]
    assert {k: v["R"] for k, v in updated.items()} == pytest.approx(
        {k: v["R"] for k, v in prev.items()}
    )
    assert updated["甲"]["B"] != pytest.approx(prev["甲"]["B"])


def test_date_and_ranking_basket():
    args = fixture()
    args[4][0][date(2016, 12, 1)]["public_by_day"] = "2017-01-13"
    with pytest.raises(ValueError, match="unpublished"):
        replay(*args)
    with pytest.raises(ValueError, match="invalid ranking"):
        replay(*args[:4], args[3], args[-1])
    assert ranks((1, 2), [(0, 2), (1, 3)], -1) == [-0.5, 0.5]


def test_ties_and_oracle_are_post_score_only():
    assert rank_summary([(2, 1), (2, -1), (1, -1)]) == (0.75, 0, 0)
    row = {
        "origin": "t",
        "cities": {
            k: {"forecast_pct": {"N": 2, "U": 2}, "observed_sign": v, "observed_pct": v}
            for k, v in zip("甲乙丙丁戊", [-1, -1, -1, 1, 1], strict=True)
        },
    }
    scores = {"甲": dict.fromkeys("BDRA", 0.5)}
    final = project(row, scores)
    assert final["cities"]["甲"]["forecast_pct"]["B"] == 2
    z = breakdown(
        [final],
        [{"origin": "t", "scores": scores}],
        {"甲": 0, "乙": 0, "丙": 0, "丁": 1, "戊": 1},
    )
    assert z["composition"]["enabled"]["exception"] == 1
