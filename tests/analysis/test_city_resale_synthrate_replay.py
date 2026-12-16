"""Recount risk sets from explicit monthly pairs on both signed calendars."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import pairwise
from math import prod
from statistics import fmean

import pytest

from tests.analysis.test_city_resale_synthbase_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthbase_replay import (
    MIRROR,
    SPAN,
    cap_values,
    check_scores,
    combine,
)
from tests.analysis.test_city_resale_synthbase_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-synthrate-20261216-v1.json"
SHA = "8693d782e345cc877ff54910ea760890389cd951dd979e575b9dd6e55c07777f"


def transitions(s, origins, keys, fs):
    pairs = Counter(
        (sign(fs[s, u, j]["R"]), sign(fs[s, t, j]["R"]))
        for j in keys
        for u, t in pairwise(origins)
    )
    u, d = pairs[-1, 1], pairs[1, -1]
    return [pairs[-1, -1] + u, u, pairs[1, 1] + d, d]


def faster(x):
    n, u, h, d = x
    if not n or not h:
        return False
    return Fraction(u, n) > Fraction(d, h)


def verify_turn(r, peers, seq, i, fs, s, v, truth, prices):
    t = seq[i]
    k = r["city"]
    assert r["stage"] == s and r["origin"] == t
    assert r["R"] == v["R"] < 0 and r["cap"] == v["cap"]
    assert r["overlap"] == (v["cap"] > 0)
    assert r["value"] == min(-v["R"] / 2, abs(v["cap"]))
    assert r["y"] == pytest.approx(truth[t, k], abs=1e-10)
    assert r["net"] == sign(truth[t, k])
    assert r["adverse"] == sign(
        prod(2 * prices[u][k] - 1 for u in range(ix(t) + 1, ix(t) + 7)) - 2000**6
    )
    assert r["market"] == pytest.approx(fmean(fs[s, t, j]["R"] for j in peers))
    assert r["bias"] == pytest.approx(
        fmean(fs[s, t, j]["R"] - truth[t, j] for j in peers), abs=1e-10
    )
    month = transitions(s, seq[i - 1 : i + 1], peers, fs)
    assert r["last"] == month
    if i < 22:
        assert (
            r["quarter"] is None
            and not r["actions"]
            and not r["mask"]
            and not r["common"]
        )
        return
    quarter = transitions(s, seq[i - 3 : i + 1], peers, fs)
    assert r["quarter"] == quarter
    flags = set()
    if faster(month):
        flags.add("B")
    if faster(quarter):
        flags.add("C")
    if len(flags) == 2:
        flags.add("P")
    if min(month[1] - month[3], quarter[1] - quarter[3]) > 0:
        flags.add("D")
    assert r["common"] == ("D" in flags and all(month[::2]) and all(quarter[::2]))
    assert r["mask"] == "".join(a for a in "PBCD" if a in flags)
    assert r["actions"] == ("" if v["cap"] > 0 else r["mask"])
    for a in r["actions"]:
        v[a] = r["value"]


def verify_detail(q):
    for tag, summary in q["detail"].items():
        rows = [
            r
            for r in q["ledger"]
            if (r["cap"] > 0) == (tag == "prior") and r["quarter"]
        ]
        for key, d in summary.items():
            batch = []
            for r in rows:
                mask = set(r["mask"]) & {"P", "D"}
                if key == "common":
                    ok = r["common"]
                elif key in ("P", "D"):
                    ok = key in mask
                else:
                    ok = (
                        mask
                        == {
                            "rate": {"P"},
                            "raw": {"D"},
                            "both": {"P", "D"},
                            "neither": set(),
                        }[key]
                    )
                if ok:
                    batch.append(r)
            assert d["n"] == len(batch) and d["net"] == sum(r["net"] for r in batch)
            assert d["small"] == [min(r["last"][::2]) for r in batch]
            months = {r["origin"] for r in batch}
            assert d["drop_month"] == min(
                sum(r["net"] for r in batch if r["origin"] != t)
                for t in [None, *months]
            )
            if not batch:
                assert d["bias"] is None and d["monthly"] is None and not d["months"]
                continue
            assert d["bias"] == pytest.approx(fmean(r["bias"] for r in batch))
            values = []
            assert d["months"].keys() == months
            for t in months:
                chosen = [r for r in batch if r["origin"] == t]
                assert d["months"][t] == [
                    len(chosen),
                    sum(r["origin"] == t for r in rows),
                    sum(r["net"] for r in chosen),
                ]
                values.append(fmean(r["bias"] for r in chosen))
            assert d["monthly"] == pytest.approx(fmean(values))


def references(values, previous, arms):
    for v in values.values():
        v.update(dict.fromkeys(arms, v["cap"]))
    for r in previous["ledger"]:
        j = r["origin"], r["city"]
        for a, old in arms.items():
            if old in r["actions"]:
                values[j][a] = r["value"]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthrate():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    prev, mirror, span = map(read, (PARENT, MIRROR, SPAN))
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        donors = sorted(g["groups"]["other48"])
        origins = [w["origin"] for w in g["windows"]]
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            references(values, prev[s][group], {"base": "B", "fold": "D"})
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            expected = set()
            for k in keys:
                peers = (
                    donors
                    if k not in donors
                    else [
                        j for i, j in enumerate(donors) if i % 3 != donors.index(k) % 3
                    ]
                )
                for i, t in enumerate(origins[20:], 20):
                    if (
                        sign(fs[s, origins[i - 1], k]["R"]) != 1
                        or sign(fs[s, t, k]["R"]) != -1
                    ):
                        continue
                    expected.add((t, k))
                    r = rows[t, k]
                    w = g["windows"][i]
                    assert w["issued_on"] == r["issued"] and ix(r["month"]) == ix(
                        w["reference_month"]
                    )
                    assert (
                        dates[ix(r["month"])] <= r["issued"] < dates[ix(r["month"]) + 1]
                    )
                    verify_turn(
                        r, peers, origins, i, fs, s, values[t, k], truth, prices
                    )
            assert expected == rows.keys() and len(rows) == len(q["ledger"])
            pairs[group].extend(rows.values())
            verify_detail(q)
            check_scores(q, seq, keys, values, truth, rows)
    for group, rows in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
