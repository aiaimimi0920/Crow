"""Forward recheck of all three alarm families, including no-action months."""

from collections import Counter

import pytest

from tests.analysis.test_city_resale_alarmspan_replay import LAST as PARENT
from tests.analysis.test_city_resale_alarmspan_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_alarmspan_replay import decisions
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-alarmexit-20261216-v1.json"
SHA = "9acdd7107db1b59342ae1580eb1a32a59ca1bc075f5fd574d16792531c3ee6d6"


def recreate(g, dates, prices, prior, arm):
    moves = {}
    seen = {}
    for w in g["windows"]:
        t = w["origin"]
        m = max(i for i, d in dates.items() if d <= w["issued_on"])
        seen[ix(t)] = m
        for k, r in prior.get(t, {}).items():
            if arm not in r["actions"]:
                continue
            start, n, h = r["starts"][arm]
            path = [prices[seen[j]][k] for j in range(ix(start) + 1, ix(t) + 1)]
            assert n == len(path)
            sign = [int(x > 1000) - int(x < 1000) for x in path]
            flags = {
                "P": h not in sign,
                "B": sign[-1] != h,
                "C": set(sign) == {-h},
                "D": ix(t) == ix(start) + 1,
            }
            actions = "".join(a for a, v in flags.items() if v)
            moves.setdefault(t, {})[k] = {
                "start": start,
                "end": w["reference_month"],
                "path": path,
                "actions": actions,
            }
    return moves


def verify(ref, rows):
    assert ref["n"] == len(rows)
    assert ref["net"] == sum(v for _, v in rows)
    if "starts" in ref:
        count = Counter()
        for start, val in rows:
            count[start] += val
        assert ref["starts"] == dict(count)
        assert ref["drop_start"] == ref["net"] - max([0, *count.values()])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_expiry_by_print():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    pairs = {}
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        prior, _ = decisions(g, dates, prices, 2)
        windows = {w["origin"]: w for w in g["windows"]}
        for key, arm in [("L", "B"), ("J", "P"), ("N", "C")]:
            target = z if key == "L" else z[key]
            moves = recreate(g, dates, prices, prior, arm)
            assert target["rows"] == moves
            verify_stats(target, g, labels, moves)
            if key == "L":
                verify_loss(target, g, labels, moves)
            for tag, stats in target["signal"].items():
                for a in "PBCD":
                    rows = []
                    for t, v in moves.items():
                        w = windows[t]
                        for k, r in v.items():
                            if a not in r["actions"] or k not in g["groups"][tag]:
                                continue
                            x = labels[t, k] * w["cities"][k]["forecast_pct"]["A"]
                            item = (r["start"], int(x < 0) - int(x > 0))
                            rows.append(item)
                            if a == "P" and key == "L":
                                pairs.setdefault((tag, k, r["end"]), []).append(
                                    (w["issued_on"], item)
                                )
                    verify(stats[a], rows)
    for tag, q in doc["first_print"].items():
        groups = [sorted(v) for k, v in pairs.items() if k[0] == tag]
        verify(q["first"], [v[0][1] for v in groups])
        verify(q["repeat"], [v[1][1] for v in groups if len(v) > 1])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
