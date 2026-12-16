"""Second price-only implementation for the within-quarter alarm."""

from collections import Counter, defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_quartileturn_replay import (
    LAST as PARENT,
)
from tests.analysis.test_city_resale_quartileturn_replay import (
    SHA as PARENT_SHA,
)
from tests.analysis.test_city_resale_quartileturn_replay import (
    quartiles,
    verify_matches,
)

LAST = "city-resale-quartileedge-20261216-v1.json"
SHA = "f67f781cf72336fd7a085d4c26827527823212167f5a73c63a7f55a590f1e63d"


def signals(g, dates, prices, lag, mode):
    waves, rows = {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, at in dates.items() if at <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        signals = waves[t] = {}
        for tag in ("primary", "other48", "market16"):
            swap = tag == "other48" or (mode == "alternate" and tag == "primary")
            peers = set(g["groups"]["market16" if swap else "other48"])
            members = set(g["groups"][tag])
            assert not peers & members
            if any(
                (members | peers) - prices.get(j, {}).keys()
                for j in range(m - 5, m + 1)
            ):
                continue
            assert all(dates[j] <= w["issued_on"] for j in range(m - 5, m + 1))
            for h in (-1, 1):
                shift = h / 2 if mode == "stress" else 0
                changes = {}
                for k in members | peers:
                    v = [prices[j][k] for j in range(m - 5, m + 1)]
                    old = prod(x + shift for x in v[:3])
                    two = prod(x - shift for x in v[3:5])
                    changes[k] = (old, two * (v[5] - shift), two, (v[5] + shift) ** 2)
                ref = [changes[j] for j in peers]
                a, b, c, d = [quartiles(col) for col in zip(*ref, strict=True)]
                qn = sum(h * (y - x) > 0 for x, y, _, _ in ref)
                mn = sum(h * (r - s) > 0 for _, _, r, s in ref)
                q = (
                    h * (b[1] - 10**9) > 0
                    and qn > len(peers) // 2
                    and min(h * (b[i] - a[i]) for i in range(3)) > 0
                )
                u = (
                    mn > len(peers) // 2
                    and min(h * (c[i] - d[i]) for i in range(3)) > 0
                )
                signals.setdefault(tag, {})[str(h)] = {
                    "speeds": qn,
                    "brakes": mn,
                    "quarter": q,
                    "month": u,
                }
                for k in members.intersection(w["cities"]):
                    if h * w["cities"][k]["forecast_pct"]["A"] <= 0:
                        continue
                    x, y, r, s = changes[k]
                    if h * (r - s) <= 0:
                        continue
                    local = h * (y - x) > 0 and h * (y - 10**9) > 0
                    flags = (
                        ("P" if u and q and local else "")
                        + ("BC" if q and u else "C" if u else "")
                        + ("D" if local else "")
                    )
                    if flags:
                        rows.setdefault(t, {})[k] = {"actions": flags}
    return waves, rows


def verify_changes(g, z, prior, labels, pairs):
    for tag, summary in z["contrast"].items():
        counts = Counter()
        for w in g["windows"]:
            t = w["origin"]
            for k, event in z["rows"].get(t, {}).items():
                if k not in g["groups"][tag] or "P" not in event["actions"]:
                    continue
                got = -w["cities"][k]["forecast_sign"]["A"] * labels[t, k]
                net = int(got > 0) - int(got < 0)
                shared = "P" in prior["rows"].get(t, {}).get(k, {}).get("actions", "")
                if shared:
                    counts["common"] += 1
                elif net:
                    counts["saved_new" if net > 0 else "spoiled_new"] += 1
                if pairs is not None:
                    pairs[tag][ix(w["reference_month"]), k].append(net)
        assert Counter(summary) == counts


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_quartileedge():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    prior = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    pairs = defaultdict(lambda: defaultdict(list))
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        for mode in ("public", "alternate", "stress"):
            z = current if mode == "public" else current[mode]
            old = prior[stage] if mode == "public" else prior[stage][mode]
            waves, moves = signals(
                g, dates, prices, 2 if stage == "initial" else 1, mode
            )
            assert waves == z["waves"] and moves == z["rows"]
            verify_stats(z, g, labels, moves)
            verify_matches(g, z, labels, moves)
            verify_loss(z, g, labels, moves)
            verify_changes(g, z, old, labels, pairs if mode == "public" else None)
    for tag, ref in doc["alignment"].items():
        counts = Counter(unique=len(pairs[tag]))
        for row in pairs[tag].values():
            if len(row) == 1:
                counts["single"] += 1
                counts["single_saved"] += int(row[0] > 0)
            else:
                assert len(row) == 2
                if 0 in row:
                    counts["flat"] += 1
                elif min(row) > 0:
                    counts["both_saved"] += 1
                elif max(row) < 0:
                    counts["both_wrong"] += 1
                else:
                    counts["opposed"] += 1
        assert counts == Counter(ref)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
