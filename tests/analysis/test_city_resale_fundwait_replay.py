"""Reconstruct the reporting calendar, integer comparisons and missing-data bounds."""

from collections import defaultdict
from datetime import date, timedelta
from itertools import product

import pytest

from tests.analysis.test_city_resale_bjfunding_source import sources as old_items
from tests.analysis.test_city_resale_bjhalf_replay import contrast, durations
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_fundbrake_replay import BJ, tally
from tests.analysis.test_city_resale_fundfill_replay import rebuild, registrations
from tests.analysis.test_city_resale_fundprice_replay import effect
from tests.analysis.test_city_resale_fundsign_replay import LAST as SIGN
from tests.analysis.test_city_resale_fundtext_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundtext_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fundtext_source import sources
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-fundwait-20261216-v1.json"
SHA = "3b5cd8fc0ef536a02bce36016951d741220b41c0b93522c96a105debe0167314"


def verify_bounds(q, g, labels, moves, missing, arm):
    for tag in ("early", "late"):
        r = q[tag]
        pool = [
            w
            for w in g["windows"]
            if (ix(w["origin"]) >= ix("2019-10")) == (tag == "late")
            and arm in moves.get(w["origin"], {}).get(BJ, {}).get("actions", "")
        ]
        assert r["speed"] == [w["origin"] for w in pool]
        gaps = [w for w in pool if w["origin"] in missing]
        assert r["gaps"] == [w["origin"] for w in gaps]
        fixed = [
            effect(w, BJ, labels)
            for w in pool
            if "P" in moves[w["origin"]][BJ]["actions"]
        ]
        assert r["fixed"] == pytest.approx(tally(fixed), abs=1e-8)
        choices = [[0, effect(w, BJ, labels)[0]] for w in gaps]
        nets = [sum(x for x, _ in fixed) + sum(p) for p in product(*choices)]
        assert r["range"] == [min(nets), max(nets)]


def check(g, z, labels, book, old, mode):
    by_month = defaultdict(list)
    for k, r in {**old_items(), **sources()}.items():
        if "speed" in r:
            d = date.fromisoformat(r["published"]) + timedelta(
                days=7 if mode == "delay" else 0
            )
            by_month[ix(str(d))].append((str(d), k, r["speed"][0]))
    snapshots = {ix(t): x for t, x in book.items()}
    moves = {}
    press = {}
    gaps = set()
    short_gaps = set()
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t)
        start = sorted(by_month[m - 2])
        later = sorted(
            r for r in by_month[m - 1] + by_month[m] if r[0] < w["issued_on"]
        )
        previous = bool(by_month[m - 3])
        votes = {r[2] for r in start + later}
        s = start[0][2] if start and len(votes) == 1 else 0
        if mode == "first" and previous:
            s = 0
        x, y = snapshots[m]["units"]
        b = snapshots[m - 1]["units"][1] if m - 1 in snapshots else None
        if not (x and y) and ix("2016-10") not in (m - 1, m - 2):
            short_gaps.add(t)
        v = None
        if ix("2016-10") not in (m - 1, m - 3):
            if x and b:
                a, c = contrast(x, durations(m - 1)[2], b, durations(m - 3)[2])
                v = a if a == c else 0
            else:
                gaps.add(t)
        short = book[t]["change"]
        if start:
            press[t] = {
                "ids": [r[1] for r in start],
                "later": [r[1] for r in later],
                "previous": previous,
                "vote": s,
                "flow": v,
                "gap": t in gaps,
                "short": short,
            }
        f = w["cities"][BJ]["forecast_pct"]["A"]
        flags = ""
        if f * s < 0:
            if s == v:
                flags += "P"
            if s == short:
                flags += "B"
            flags += "C"
        if v and v * f < 0:
            flags += "D"
        if flags:
            moves[t] = {BJ: {"actions": flags}}
    assert z["press"] == press and z["rows"] == moves
    verify_stats(z, g, labels, moves)
    verify_bounds(z["bounds"], g, labels, moves, gaps, "C")
    if mode == "public":
        verify_loss(z, g, labels, moves)
        verify_bounds(z["previous"], g, labels, old["rows"], short_gaps, "B")


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_lag():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    previous = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    prior = registrations(load(SIGN, doc["inputs"][SIGN]))
    book = rebuild(prior, False)
    for stage, g in panel.items():
        assert max(w["issued_on"] for w in g["windows"]) < doc["funding_retrieved"][:10]
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for mode in ("public", "first", "delay"):
            q = z if mode == "public" else z[mode]
            check(g, q, labels, book, previous[stage], mode)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
