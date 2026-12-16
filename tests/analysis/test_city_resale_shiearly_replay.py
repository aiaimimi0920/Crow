"""Independent paired-rate actions, batch ceilings and half-year spacing."""

from collections import defaultdict

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_shiwedge_replay import LAST as PARENT
from tests.analysis.test_city_resale_shiwedge_replay import SHA as PARENT_SHA

LAST = "city-resale-shiearly-20261216-v1.json"
SHA = "46c07eaa5bb25b3a4871561980c4ef6f88b7f6e25d171200a0dbeb610acaeb05"


def diagnostic(events):
    months = defaultdict(list)
    first = {}
    spaced = 0
    for t, k, h, v in sorted(events):
        months[t, h].append(v)
        if v > 0 and ix(t) - first.get(k, -1000) >= 6:
            first[k] = ix(t)
            spaced += 1
    pos = tie = neg = 0
    for values in months.values():
        n = values.count(1)
        if sum(values) > 0:
            pos += n
        elif sum(values) == 0:
            tie += n
        else:
            neg += n
    return {
        "n": len(events),
        "by_batch": [pos, tie, neg],
        "spaced_rescues": spaced,
        "hindsight_only": sum(sum(a) for a in months.values() if sum(a) > 0),
        "rescues": pos + tie + neg,
        "harm": sum(a.count(-1) for a in months.values()),
    }


def verify_groups(z, g, moves, labels, prices, calendar):
    for tag, q in z["signal"].items():
        seq = g["windows"][0 if tag == "primary" else 19 :]
        arms = {a: [] for a in "PBCD"}
        for name, ws in [
            ("all", seq),
            ("recent", seq[-70:]),
            ("funded", [r for r in seq if calendar[r["origin"]]]),
        ]:
            stats = {
                k: {"n": 0, "wrong": 0, "zero": 0}
                for k in ("abstain", "flat", "same", "opposite")
            }
            events = []
            for w in ws:
                t = w["origin"]
                for k in g["groups"][tag]:
                    f = w["cities"][k]["forecast_pct"]["A"]
                    x = prices[ix(w["reference_month"])][k] - 1000
                    y = labels[t, k]
                    key = (
                        "same"
                        if f * x > 0
                        else "opposite"
                        if f * x < 0
                        else "flat"
                        if f
                        else "abstain"
                    )
                    stats[key]["n"] += 1
                    stats[key]["wrong"] += int(f * y < 0)
                    stats[key]["zero"] += int(not y)
                    if key == "same":
                        event = (
                            t,
                            k,
                            int(f > 0) - int(f < 0),
                            int(f * y < 0) - int(f * y > 0),
                        )
                        events.append(event)
                        if name == "all":
                            for a in moves.get(t, {}).get(k, {}).get("actions", ""):
                                arms[a].append(event)
            assert q[name] == {"partition": stats, "agreement": diagnostic(events)}
        assert q["arms"] == {k: diagnostic(v) for k, v in arms.items()}


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_pre_turn():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        original = source[stage]
        for report, src in [(z, original), (z["delayed"], original["delayed"])]:
            moves = {}
            for w in g["windows"]:
                t = w["origin"]
                m = max(q for q, d in dates.items() if d <= w["issued_on"])
                signal = src["calendar"][t]
                if not signal:
                    continue
                assert signal["span"][-1] < w["issued_on"]
                for k, r in w["cities"].items():
                    f = r["forecast_pct"]["A"]
                    x = prices[m][k] - 1000
                    if f * x <= 0:
                        continue
                    a, b, c, d, e, l = [
                        p / 2 if x > 0 else -p / 2 for p in signal["twice"]
                    ]
                    sh = a > 1 and b > 1
                    sp = e > 101 and l > 101
                    gov = c < -100 and d < -100
                    arms = "".join(
                        k
                        for k, ok in zip(
                            "PBCD", [gov and sh, sp and sh, sh, gov], strict=True
                        )
                        if ok
                    )
                    moves.setdefault(t, {})[k] = {"actions": arms, "local_tick": x}
            assert moves == report["rows"]
            verify_stats(report, g, labels, moves)
            verify_groups(report, g, moves, labels, prices, src["calendar"])
            if report is z:
                verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
