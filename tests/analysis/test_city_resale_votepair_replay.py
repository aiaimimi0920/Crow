"""Count votes afresh and compare both models on exactly the same released months."""

from collections import defaultdict
from statistics import mean

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_votelatch_replay import LAST as PARENT
from tests.analysis.test_city_resale_votelatch_replay import SHA as PARENT_SHA

LAST = "city-resale-votepair-20261216-v1.json"
SHA = "3858193084fcc6d0965ec2d8880757ad3263b07881840da0811e8f7da7954cad"


def sign(x):
    return int(x > 0) - int(x < 0)


def majority(w, keys):
    result = []
    for arm in "LT":
        values = [sign(w["cities"][k]["forecast_pct"][arm]) for k in keys]
        result.append(
            int(values.count(1) > len(keys) // 2)
            - int(values.count(-1) > len(keys) // 2)
        )
    return result


def compare(x, y, strict):
    if x not in ([1, -1], [-1, 1]):
        return [0, 0]
    return [
        h if h == y[i] and (y[1 - i] == h or (not strict and not y[1 - i])) else 0
        for i, h in enumerate(x)
    ]


def rebuild(g, votes, prices, labels, strict):
    moves = {}
    turns = {}
    keys = set(g["groups"]["joint"])
    for i, w in enumerate(g["windows"]):
        if i < 20:
            continue
        t = w["origin"]
        old, new = votes["windows"][i - 1 : i + 1]
        assert new["issued_on"] == w["issued_on"] > old["issued_on"]
        common = compare(majority(old, keys), majority(new, keys), strict)[0]
        for k, r in w["cities"].items():
            f, s = compare(majority(old, keys - {k}), majority(new, keys - {k}), strict)
            if not (f or s or common):
                continue
            t0 = old["cities"][k]["forecast_pct"]
            other = new["cities"][k]["forecast_pct"]["T"]
            if k in keys and common == -1 and t0["T"] > 0 > other:
                prev = labels[old["origin"], k]
                turns.setdefault(t, {})[k] = [
                    sign(t0["L"]),
                    sign(prev),
                    sign(labels[t, k]),
                ]
            a, l = [r["forecast_pct"][j] for j in "AL"]
            x = prices[ix(t) - 1 - int(w["issued_on"] == w["origin"])][k] - 1000
            flags = ""
            if a > 0 and l > 0 and x >= 0:
                flags = "PB" if f < 0 else "D" if s < 0 else ""
            if a < 0 and l < 0 and x <= 0:
                flags = "PC" if f > 0 else "D" if s > 0 else ""
            moves.setdefault(t, {})[k] = {
                "actions": flags,
                "common": common,
                "full": f,
                "simple": s,
                "tick": x,
                "T": other,
                "A": a,
                "L": l,
            }
    return moves, turns


def paired(g, moves, labels, z):
    for tag, groups in z["paired"].items():
        for key, stats in groups.items():
            buckets = defaultdict(list)
            for t, rows in moves.items():
                for k, r in rows.items():
                    h = r[key]
                    if k not in g["groups"][tag] or not h or sign(r["tick"]) == h:
                        continue
                    mask = (r["T"] * h < 0, r["L"] * h < 0)
                    if any(mask):
                        name = ("up_" if h > 0 else "down_") + {
                            (True, True): "TL",
                            (True, False): "T",
                            (False, True): "L",
                        }[mask]
                        buckets[name].append((r, labels[t, k], h))
            assert stats.keys() == buckets.keys()
            for name, b in buckets.items():
                ref = stats[name]
                assert ref["n"] == len(b)
                assert ref["net"] == sum(sign(y * h) for _, y, h in b)
                for a, p in ref["base"].items():
                    assert p["hits"] == sum(sign(r[a]) == sign(y) for r, y, h in b)
                    assert p["held"] == sum(sign(r[a]) == h for r, y, h in b)
                    assert p["mae"] == pytest.approx(
                        mean(abs(r[a] - y) for r, y, h in b)
                    )
                    assert p["flip_delta"] == pytest.approx(
                        sum(
                            abs(y + r[a] / 2) - abs(y - r[a])
                            for r, y, h in b
                            if sign(r[a]) != h and r[a]
                        )
                    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_pair():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    key = "city-resale-votetwin-20261215-v1.json"
    votes = load(key, doc["inputs"][key])["publication_proxy"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for strict, target in [(False, z), (True, z["strict_vote"])]:
            moves, turns = rebuild(g, votes[stage], prices, labels, strict)
            assert target["rows"] == moves
            assert target["turns"] == turns
            paired(g, moves, labels, target)
            verify_stats(target, g, labels, moves)
            if not strict:
                verify_loss(target, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
