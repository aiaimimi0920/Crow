"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import LAST as PARENT
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    extend,
    ix,
    load,
    outcomes,
    tables,
    verify_stats,
)
from tests.analysis.test_city_resale_gjshift_replay import SHA as PARENT_SHA

LAST = "city-resale-sellpair-20261216-v1.json"
SHA = "22ab6e10e84bb0cc8d9c49ef9c19dabac6e4458219722e672cc3af5ba3497807"

import csv
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256


def articles(doc, key):
    f = f"docs/analysis/six-month/CITY_RESALE_{key}_SOURCES_20261215.csv"
    data = (ROOT.parents[1] / f).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][f]
    groups = defaultdict(list)
    for r in csv.DictReader(data.decode().splitlines()):
        d = r["published"]
        groups[ix(d) + int(int(d[8:]) >= 12)].append(r)
    return groups


def single(values):
    seq = set(values)
    return seq.pop() if len(seq) == 1 else 0


def entrant(r):
    def edges(s):
        x = Decimal(s)
        step = Decimal(10) ** x.as_tuple().exponent / 2
        return x - step, x + step

    a, b = edges(r["buyers_pct"])
    x, y = edges(r["listings_pct"])
    return int(a > max(0, y)) - int(b < min(0, x))


def reconstruct(doc):
    asks = articles(doc, "ASKTURN")
    bids = articles(doc, "BARGAIN")
    entries = articles(doc, "BUYERFLOW")
    name = "city-resale-askturn-20261215-v1.json"
    old = load(name, doc["inputs"][name])
    signals = {}
    for w in old["publication_proxy"]["initial"]["windows"]:
        t = w["origin"]
        m = ix(t)
        allow = [
            r for r in bids[m] if r["kind"] in {"M", "Q"} and ix(r["month"]) == m - 1
        ]
        volume = single(int(r["volume"]) for r in allow if r["kind"] == "M")
        b = single(int(r["firm"]) for r in allow) if volume else 0
        quotes = [
            int(r["quote"])
            for r in asks[m]
            if r["city"] == "北京" and r["period"] != "L"
        ]
        weekly = w["cities"]["北京"]["evidence"]["weekly"]
        if weekly:
            assert weekly["proxy_day"] < t
            quotes.append(weekly["quote"])
        c = single(quotes)
        d = single(entrant(r) for r in entries[m])
        vs = [b, c, d]
        p = int(vs.count(1) >= 2 and -1 not in vs) - int(
            vs.count(-1) >= 2 and 1 not in vs
        )
        if any(vs):
            signals[t] = [p, b, c, d]
    return signals


def verify(doc, signals, parent=PARENT, parent_sha=PARENT_SHA):
    assert doc["inputs"][parent] == parent_sha
    assert doc["signals"] == signals

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        moves = {}
        for w in g["windows"]:
            t = w["origin"]
            if t not in signals:
                continue
            assert t <= w["issued_on"]
            f = w["cities"]["北京"]["forecast_pct"]["A"]
            actions = "".join(a for i, a in enumerate("PBCD") if signals[t][i] * f < 0)
            moves[t] = {"北京": {"actions": actions}}
        assert z["rows"] == moves
        verify_stats(z, g, outcomes(stage, g, prices, dates), moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_seller_votes():
    doc = load(LAST, SHA)
    verify(doc, reconstruct(doc))
