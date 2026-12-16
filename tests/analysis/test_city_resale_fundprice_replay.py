"""Rebuild the housing and general-loan rates without the archived signal logic."""

import csv
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from itertools import combinations, product

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_fundbrake_replay import BJ, tally
from tests.analysis.test_city_resale_fundfill_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundfill_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-fundprice-20261216-v1.json"
SHA = "873dcaef0003038b9e7d8571ac0a15e4e8a433409379207630b23d0b64bb8844"


def rate_book(doc):
    sheet = "docs/analysis/six-month/CITY_RESALE_CREDITWEDGE_SOURCES_20261215.csv"
    raw = (ROOT.parents[1] / sheet).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][sheet]
    quotes = {}
    for r in csv.DictReader(raw.decode().splitlines()):
        q = r["quarter"]
        m = int(q[:4]) * 12 + 3 * int(q[-1]) - 1
        h = int(Decimal(r["housing_pct"]) * 100)
        spread = h - int(Decimal(r["general_pct"]) * 100)
        assert spread == int(r["spread_bp"])
        quotes[m] = (r["strict"], q, h, spread)
    return quotes


def price(book, w):
    i = ix(w["origin"])
    visible = [
        m for m, (day, *_) in book.items() if day < w["issued_on"] and i - 5 <= m < i
    ]
    q = h = b = None
    if visible:
        m = max(visible)
        _, q, x, y = book[m]
        if m - 3 in book and book[m - 3][0] < w["issued_on"]:
            h = x - book[m - 3][2]
            b = y - book[m - 3][3]
    return {"quarter": q, "housing": h, "spread": b}


def effect(w, k, labels):
    f = w["cities"][k]["forecast_pct"]["A"]
    y = labels[w["origin"], k]
    return (int(f * y < 0) - int(f * y > 0), abs(y + f / 2) - abs(y - f))


def check(z, g, labels, ref, quotes, main):
    moves = {}
    split = defaultdict(list)
    periods = defaultdict(list)
    buckets = defaultdict(list)
    seen = set()
    for w in g["windows"]:
        t = w["origin"]
        old = ref["rows"].get(t, {}).get(BJ, {}).get("actions", "")
        if "C" not in old:
            continue
        speed = "P" in old
        s = 1 if w["cities"][BJ]["forecast_pct"]["A"] > 0 else -1
        r = quotes[t]
        q, h, b = r["quarter"], r["housing"], r["spread"]
        state = (
            "missing"
            if h is None
            else "against"
            if h * s < -1
            else "confirm"
            if h * s > 1
            else "unclear"
        )
        a = ""
        diff = effect(w, BJ, labels)
        if speed:
            split[state].append(diff)
            if h is not None and h * s >= -1:
                a = "PB" if h * s >= 2 else "B"
            if b is not None and b * s >= 3:
                a += "C"
        if state == "confirm":
            a += "D"
            buckets[q, s].append((speed, diff[0]))
        moves[t] = {
            BJ: {"actions": a, "state": state, "quarter": q, "speed_match": speed}
        }
        for k in a:
            if (k, q, s) not in seen:
                seen.add((k, q, s))
                periods[k, "first"].append(diff)
            periods[k, "early" if ix(t) < ix("2019-10") else "late"].append(diff)
            if min(abs(ix(t) - ix(m)) for m in ("2015-09", "2023-04")) >= 6:
                periods[k, "clean"].append(diff)
    assert z["rows"] == moves
    for name in ("confirm", "against", "missing", "unclear"):
        assert z["credit"][name] == pytest.approx(tally(split[name]), abs=1e-8)
    for k in "PBCD":
        for tag in ("early", "late", "first", "clean"):
            assert z["periods"][k][tag] == pytest.approx(
                tally(periods[k, tag]), abs=1e-8
            )
    options = []
    for group in buckets.values():
        n = sum(on for on, d in group)
        options.append([sum(x) for x in combinations([d for on, d in group], n)])
    assert z["strata"] == dict(Counter(str(sum(x)) for x in product(*options)))
    verify_stats(z, g, labels, moves)
    if main:
        verify_loss(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_price():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    book = rate_book(doc)
    parent = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        quotes = {w["origin"]: price(book, w) for w in g["windows"]}
        assert z["rates"] == quotes
        old = parent["publication_proxy"][stage]
        check(z, g, labels, old, quotes, True)
        for k in ("bounded", "delay"):
            check(z[k], g, labels, old[k], quotes, False)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
