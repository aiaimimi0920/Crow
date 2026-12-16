"""Independently test the implicit previous-week level at all rounding corners."""

from datetime import date
from fractions import Fraction
from itertools import product

import pytest

from tests.analysis.test_city_resale_baseweek_replay import archive, decisions
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_mtdpace_replay import checks, reports
from tests.analysis.test_city_resale_weekclock_replay import LAST as PARENT
from tests.analysis.test_city_resale_weekclock_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_weekclock_replay import lookup

LAST = "city-resale-weekshift-20261216-v1.json"
SHA = "1cb88b0b3ec717c9eb2e8b9224919a53fea4e86e75a5f75537520c69eedade10"


def sign(n):
    return int(n > 0) - int(n < 0)


def evaluate(old, new, same):
    (m, _), (x, _, a, _), _ = old
    (n, _), (y, _, b, _), w = new
    if w <= -100 or min(x, y) <= 0:
        return {"state": "unidentified"}

    def ends(v):
        return [v - Fraction(1, 2), v + Fraction(1, 2)]

    def overlap(ranges):
        return max(map(min, ranges)) <= min(map(max, ranges))

    ratios = [v / 100 for v in ends(100 + w)]
    ranges = [[10 * (b - a - 1), 10 * (b - a + 1)]]
    if same:
        ranges.append([n - m - 1, n - m + 1])
    revised = [q + q / r - p for p, q, r in product(ends(x), ends(y), ratios)]
    fixed = [p * r for p, r in product(ends(x), ratios)]
    shift = [q / r - p for p, q, r in product(ends(x), ends(y), ratios)]
    return {
        "state": "ok",
        "fixed": overlap([fixed, ends(y)]),
        "original": overlap([fixed, ends(y), *ranges]),
        "revised": overlap([revised, *ranges]),
        "published": sign(w),
        "direct": sign(y - x) if abs(y - x) > 1 else 0,
        "shift": int(min(shift) > 0) - int(max(shift) < 0),
    }


def verify(index, quality, info):
    comparisons = lookup(index, quality, info)
    groups = {}
    for c, r in comparisons.items():
        if "week" not in r:
            continue
        p = r["week"]
        d, _, _, rows = index[c]
        e, _, _, old = index[p]
        same = d[:7] == e[:7]
        facts = {}
        arms = {}
        for k in rows.keys() & old.keys():
            if d[:4] != e[:4]:
                facts[k] = {"state": "new_year"}
            elif quality[c][k]["reject"] or quality[p][k]["reject"]:
                facts[k] = {"state": "conflict"}
            else:
                q = facts[k] = evaluate(old[k], rows[k], same)
                if q["state"] != "ok":
                    continue
                choices = arms[k] = []
                for h in (-1, 1):
                    a, b = q["direct"] * h, q["published"] * h
                    flags = [
                        a > 0 and b < 0 and not q["fixed"],
                        b < 0 and not q["fixed"],
                        b < 0,
                        a < 0 and b > 0,
                    ]
                    choices.append(
                        "".join(
                            k
                            for k, active in zip("PBCD", flags, strict=True)
                            if active and q["revised"]
                        )
                    )
        groups[c] = {"previous": p, "same_month": same, "facts": facts, "arms": arms}
    return groups


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_shift():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    index = reports(doc, lambda name: load(name, doc["inputs"][name]))
    info = archive(index)
    groups = verify(index, checks(index), info)
    assert groups == doc["pools"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for lag, q in [(0, z), (7, z["delayed"])]:
            moves = decisions(index, info, g, dates, prices, lag)
            for w in g["windows"]:
                t = w["origin"]
                for k, r in moves.get(t, {}).items():
                    c = r["code"]
                    entry = moves[t][k] = {"code": c, "actions": ""}
                    if c not in groups or k not in groups[c]["arms"]:
                        continue
                    f = w["cities"][k]["forecast_pct"]["A"]
                    old = groups[c]["previous"]
                    assert index[old][1] < index[c][1]
                    assert (
                        date.fromisoformat(w["issued_on"])
                        - date.fromisoformat(index[c][1])
                    ).days > lag
                    entry.update(
                        n=len(groups[c]["arms"]),
                        actions=groups[c]["arms"][k][int(f > 0)],
                    )
            assert moves == q["rows"]
            verify_stats(q, g, labels, moves)
            if not lag:
                verify_loss(q, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
