"""Independent dated refill and inverse-rate validation by rational inequalities."""

from fractions import Fraction
from math import ceil, floor

import pytest

from tests.analysis.test_city_resale_bjhalf_replay import contrast, durations
from tests.analysis.test_city_resale_fanbrake_replay import context
from tests.analysis.test_city_resale_fundbrake_replay import BJ, tally
from tests.analysis.test_city_resale_fundfill_source import DIGEST, SHEET, sources
from tests.analysis.test_city_resale_fundsign_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundsign_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fundsign_replay import check, registrations
from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load, outcomes

LAST = "city-resale-fundfill-20261216-v1.json"
SHA = "bf1194b89f5c23404f88d002deedae17b5449b1dcdc89ea6471d2b929b682a00"


def rebuild(prior, bounded):
    book = {}
    notes = sources()
    for t, r in prior.items():
        m = ix(t) - 1
        visible = {
            ix(q["month"]): q
            for q in notes.values()
            if q["published"] < t and ix(q["month"]) in (m, m - 1)
        }
        assert ix("2016-10") not in visible
        pair = []
        for i, b in enumerate(r["units"]):
            units = set(b or [])
            if m - i in visible:
                units.add(visible[m - i]["units"])
            pair.append([min(units), max(units)] if units else None)
        x, y = pair
        code = visible.get(m, {}).get("permille")
        state = interval = None
        if bounded and code is not None and len(set(x)) == 1:
            lo = 1 + Fraction(code, 1000) - Fraction(1, 2000)
            hi = lo + Fraction(1, 1000)
            interval = [ceil(x[0] / hi), floor(x[0] / lo)]
            if y is None:
                state = "derived"
                y = interval
            elif Fraction(x[0], y[1]) > hi or Fraction(x[1], y[0]) < lo:
                state = "conflict"
                y = None
            else:
                state = "compatible"
        votes = (
            contrast(x, durations(m)[2], y, durations(m - 1)[2]) if x and y else None
        )
        level = 0
        if x and t[:7] >= "2012-08":
            level = 1 if min(x) > 15000 else -1 if max(x) < 10000 else 0
        book[t] = {
            "units": [x, y],
            "level": level,
            "daily": votes,
            "change": votes[0] if votes and len(set(votes)) == 1 else 0,
            "state": state,
            "check": interval,
            "active": sorted([q["month"] for q in visible.values()], reverse=True),
        }
    return book


def difference(g, labels, z, old):
    def events(q):
        return {t for t, r in q["rows"].items() if "P" in r[BJ]["actions"]}

    a, b = events(z), events(old)
    for k, selected in (("added", a - b), ("removed", b - a)):
        d = z["difference"][k]
        assert d["months"] == sorted(selected)
        for tag in ("all", "purged"):
            seq = []
            for w in g["windows"]:
                t = w["origin"]
                if t not in selected:
                    continue
                if tag == "purged" and any(
                    ix("2017-02") <= i <= ix("2018-06")
                    for i in range(ix(t) + 1, ix(t) + 7)
                ):
                    continue
                f = w["cities"][BJ]["forecast_pct"]["A"]
                y = labels[t, BJ]
                seq.append(
                    (int(f * y < 0) - int(f * y > 0), abs(y + f / 2) - abs(y - f))
                )
            assert d[tag] == pytest.approx(tally(seq), abs=1e-8)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_refill():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["sources"][SHEET] == DIGEST
    parent = load(PARENT, PARENT_SHA)
    prior = registrations(parent)
    panel, dates, prices = context(doc)
    for mode in ("exact", "bounded"):
        book = rebuild(prior, mode == "bounded")
        assert book == doc["registrations"][mode]
        for stage, g in panel.items():
            labels = outcomes(stage, g, prices, dates)
            first = doc["publication_proxy"][stage]
            z = first if mode == "exact" else first[mode]
            old = parent["publication_proxy"][stage]
            for lag, q, o in ((0, z, old), (7, z["delay"], old["delay"])):
                check(q, book, g, labels, lag)
                difference(g, labels, q, o)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
