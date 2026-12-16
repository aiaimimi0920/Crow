"""Check catch-up votes and both sides of every matching bound."""

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_postflow_replay import bounds
from tests.analysis.test_city_resale_postyear_replay import LAST as PARENT
from tests.analysis.test_city_resale_postyear_replay import SHA as PARENT_SHA

LAST = "city-resale-postbend-20261216-v1.json"
SHA = "39ddbe948c237720a587926c30bcb3a0ef74615cdb428048e91dd7a4489816f6"


def rebuild(g, prior, excluded):
    moves = {}
    records = {}
    for w in g["windows"]:
        t = w["origin"]
        for h in (1, -1):
            values = {}
            for k, r in prior.get(t, {}).items():
                f = w["cities"][k]["forecast_pct"]["A"]
                if k == excluded or "ratios" not in r or f * h <= 0:
                    continue
                level, pace = r["ratios"]
                a, b = bounds(level, -h), bounds(pace, h)
                values[k] = (min(a), max(a), min(b), max(b))
                records[t, k] = {"R": min(a), "F": min(b), "W": -abs(f), "h": h}
            for k, (a, _, b, _) in values.items():
                flags = ""
                others = [v for j, v in values.items() if j != k]
                if len(others) >= 3:
                    last = max(v[1] for v in others) < a
                    smaller = [v for v in others if v[3] < b]
                    fast = b > -h and len(smaller) > len(others) // 2
                    flags = "".join(
                        arm
                        for arm, ok in zip(
                            "PBCD",
                            [
                                last and fast,
                                last,
                                fast,
                                last and fast and smaller == others,
                            ],
                            strict=True,
                        )
                        if ok
                    )
                moves.setdefault(t, {})[k] = {
                    "month": prior[t][k]["month"],
                    "actions": flags,
                }
    return moves, records


def dominates(low, high, fields):
    if fields == "monthly" and low["origin"] != high["origin"]:
        return False
    return low["h"] == high["h"] and all(
        low[a] <= high[a] for a in ("RFW" if fields == "monthly" else fields)
    )


def proof(cases, name, p):
    used = set()
    for i, j in p["pairs"]:
        assert (
            0 <= i < len(cases)
            and 0 <= j < len(cases)
            and i not in used
            and j not in used
        )
        assert cases[i]["net"] == 1 and cases[j]["net"] == -1
        assert dominates(cases[i], cases[j], name)
        used.update([i, j])
    assert p["max_net"] == sum(r["net"] == 1 for r in cases) - len(p["pairs"])
    selected = set(p["selected"])
    assert selected.issubset(range(len(cases))) and len(selected) == len(p["selected"])
    assert p["max_net"] == sum(cases[i]["net"] for i in selected)
    for i in selected:
        assert all(
            j in selected or not dominates(cases[i], r, name)
            for j, r in enumerate(cases)
        )


def check_limits(z, g, records, labels):
    for tag, q in z["ceiling"].items():
        keys = {(t, k) for t, k in records if k in g["groups"][tag]}
        assert len(keys) == len(q["rows"])
        for r in q["rows"]:
            key = r["origin"], r["city"]
            keys.remove(key)
            assert records[key]["h"] == r["h"]
            y = labels[key] * r["h"]
            assert r["net"] == int(y < 0) - int(y > 0)
        for a in "RFW":
            actual = [records[r["origin"], r["city"]][a] for r in q["rows"]]
            assert [r[a] for r in q["rows"]] == [
                sorted(set(actual)).index(v) for v in actual
            ]
        assert set(q["proofs"]) == {"R", "F", "W", "RF", "RFW", "monthly"}
        for name, p in q["proofs"].items():
            proof(q["rows"], name, p)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_postbend():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        prior = load(PARENT, PARENT_SHA)["publication_proxy"][stage]
        for target, old, excluded in [
            (z, prior, None),
            (z["delayed"], prior["delayed"], None),
            (z["without"], prior, "杭州"),
        ]:
            moves, records = rebuild(g, old["rows"], excluded)
            assert moves == target["rows"]
            verify_stats(target, g, labels, moves)
            if target is not z["delayed"]:
                check_limits(target, g, records, labels)
            if target is z:
                verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
