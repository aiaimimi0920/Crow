"""Forward-assign recovered articles and compare interventions with sealed predecessors."""

from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta

import pytest

from tests.analysis.test_city_resale_bjfunding_replay import LAST as SPEED
from tests.analysis.test_city_resale_bjfunding_source import sources as old_items
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_fundbrake_replay import BJ, tally
from tests.analysis.test_city_resale_fundfill_replay import LAST as FILL
from tests.analysis.test_city_resale_fundfill_replay import rebuild, registrations
from tests.analysis.test_city_resale_fundprice_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundprice_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fundprice_replay import effect, price, rate_book
from tests.analysis.test_city_resale_fundsign_replay import LAST as SIGN
from tests.analysis.test_city_resale_fundtext_source import DIGEST, RECOVERY, sources
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-fundtext-20261216-v1.json"
SHA = "ce081b60464edc7cc15270a6e42691f386f8e3a0361fbc3c55f1e08761307409"


def verify(g, labels, z, book, quotes, mode, items, extra):
    days = [date.fromisoformat(w["issued_on"]) for w in g["windows"]]
    groups = defaultdict(list)
    for k, r in items.items():
        if "speed" not in r or mode == "omit" and k in ("9314062", "9685718"):
            continue
        d = date.fromisoformat(r["published"]) + timedelta(
            days=int(mode == "delay") * 7
        )
        groups[bisect_right(days, d)].append((d, k, r["speed"][0]))
    moves = {}
    press = {}
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        if not groups[i]:
            continue
        reports = sorted(groups[i])
        ids = [k for d, k, s in reports]
        votes = [s for d, k, s in reports]
        conflict = max(votes) != min(votes)
        s = (
            0
            if conflict or mode == "two" and reports[0][0] == reports[-1][0]
            else votes[0]
        )
        v = book[t]["change"]
        q = price(quotes, w)
        f = w["cities"][BJ]["forecast_pct"]["A"]
        a = ""
        if s * f < 0:
            a = "B"
            if v == s:
                a = "PB"
                if q["spread"] is not None and q["spread"] * s < -2:
                    a += "C"
                if q["housing"] is not None and q["housing"] * s < -1:
                    a += "D"
            moves[t] = {BJ: {"actions": a, "recovered": any(k in extra for k in ids)}}
        press[t] = {
            "ids": ids,
            "conflict": conflict,
            "speed": s,
            "volume": v,
            "actions": a,
        }
    assert z["press"] == press
    assert z["rows"] == moves
    verify_stats(z, g, labels, moves)
    if mode == "public":
        verify_loss(z, g, labels, moves)


def compare(g, labels, z, old):
    for a, (ref, b) in zip("PBCD", old, strict=True):
        past = {t for t, r in ref["rows"].items() if b in r[BJ]["actions"]}
        current = {t for t, r in z["rows"].items() if a in r[BJ]["actions"]}
        q = z["change"][a]
        assert q["add"] == sorted(current - past)
        assert q["drop"] == sorted(past - current)
        for tag, ts in (
            ("before", past),
            ("early", {t for t in current if t < "2019-10"}),
            ("late", {t for t in current if t >= "2019-10"}),
        ):
            seq = [effect(w, BJ, labels) for w in g["windows"] if w["origin"] in ts]
            assert q[tag] == pytest.approx(tally(seq), abs=1e-8)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_recovery():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["sources"][RECOVERY] == DIGEST
    panel, dates, prices = context(doc)
    quotes = rate_book(doc)
    prior = registrations(load(SIGN, doc["inputs"][SIGN]))
    book = rebuild(prior, False)
    assert book == load(FILL, doc["inputs"][FILL])["registrations"]["exact"]
    extra = {k: r for k, r in sources().items() if "speed" in r}
    items = {**old_items(), **extra}
    parents = [
        load(k, doc["inputs"][k])["publication_proxy"] for k in (FILL, SPEED, PARENT)
    ]
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for mode in ("public", "delay", "two", "omit"):
            verify(
                g,
                labels,
                z if mode == "public" else z[mode],
                book,
                quotes,
                mode,
                items,
                extra,
            )
        fill, speed, rates = (p[stage] for p in parents)
        compare(g, labels, z, [(fill, "P"), (speed, "P"), (rates, "C"), (rates, "P")])
        assert max(w["issued_on"] for w in g["windows"]) < min(
            r["retrieved"][:10] for r in items.values()
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
