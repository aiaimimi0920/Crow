from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_bearexit_replay import reconstruct
from tests.analysis.test_city_resale_bearorigin_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearorigin_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bearvintage_replay import check_scores, runs
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_origin_replay import paths
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-bearpath-20261216-v1.json"
SHA = "975ffb1efc6b6392f5ffa4aa408b44ce450ee17fd26b71717542d966e7d10415"


KEYS = ("primary", "other48", "market16")


def totals(rows):
    return [len(rows), sum(r["net"] for r in rows), sum(r["adverse"] for r in rows)]


def compare(q, seq, keys, fs, s, truth, rows):
    for tag, batch in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        v = q[tag]
        check_scores(v, keys, batch, fs, s, truth, rows)
        data = [r for (t, k), r in rows.items() if t >= batch[0]]
        for a in "PBCD":
            audit = v["audit"][a]
            assert [audit[k] for k in ("n", "net", "adverse")] == totals(
                [r for r in data if a in r["actions"]]
            )
        keep = [r for r in data if "P" in r["actions"]]
        assert v["outside"] == totals(
            [r for r in keep if int(r["origin"][:4]) not in (2019, 2022)]
        )
        assert v["layers"] == {
            a: totals([r for r in keep if r["layer"] == a]) for a in "UXZBLJAR"
        }
        p = v["audit"]["P"]
        assert p["drop_city"] == min(
            [p["net"]] + [sum(r["net"] for r in keep if r["city"] != k) for k in keys]
        )
        assert p["drop_six"] == min(
            [p["net"]]
            + [
                sum(r["net"] for r in keep if not 0 <= ix(r["origin"]) - ix(u) < 6)
                for u in batch
            ]
        )


def combine(rows):
    order = {}
    last = {}
    spaced = []
    parts = defaultdict(list)
    for r in sorted(rows, key=lambda a: a["issued"]):
        if "P" not in r["actions"]:
            continue
        k = r["city"]
        key = r["month"], k
        if key in order:
            assert order[key]["stage"] == "revision" and r["stage"] == "initial"
            assert ix(r["origin"]) - ix(order[key]["origin"]) == 1
            continue
        order[key] = r
        if k not in last or ix(r["origin"]) - last[k] >= 6:
            spaced.append(r)
            last[k] = ix(r["origin"])
    matches = []
    for (m, k), r in sorted(order.items()):
        pair = [
            x
            for x in rows
            if "P" in x["actions"] and (x["month"], x["city"]) == (m, k) and x is not r
        ]
        if pair:
            (other,) = pair
            matches.append([m, k, r["net"], other["net"]])
        parts["both" if pair else r["stage"]].append(r)
    return {
        "unique": totals(order.values()),
        "spaced": totals(spaced),
        "matches": matches,
        "parts": {a: totals(parts[a]) for a in ("both", "initial", "revision")},
    }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bearpath():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    path = paths(lambda name: load(name, doc["inputs"][name]), panel)
    paired = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        book = reconstruct(s, g, prices, fs, runs(g, s, fs))
        windows = g["windows"]
        by_month = {ix(w["origin"]): w for w in windows}
        for group in KEYS:
            keys = g["groups"][group]
            seq = [w["origin"] for w in windows if keys[0] in w["cities"]]
            for tag in ("long", "short"):
                q = doc["publication_proxy"][s][group][tag]
                rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
                expected = {
                    (t, k)
                    for (t, k), (u, n, *_) in book.items()
                    if k in keys
                    and t == u
                    and (n >= 6) == (tag == "long")
                    and path[s, ix(t), k][0] == path[s, ix(t) - 1, k][0] == 1
                }
                assert len(rows) == len(q["ledger"]) and expected == rows.keys()
                for (t, k), r in rows.items():
                    i = ix(t)
                    m = i - (2 if s == "initial" else 1)
                    assert r["stage"] == s and r["issued"] == by_month[i]["issued_on"]
                    assert (
                        dates[m] <= r["issued"] < dates[m + 1]
                        and ix(r["month"] + "-01") == m
                    )
                    _, n, counts, *_ = book[t, k]
                    assert n == r["span"]
                    prior = [
                        *path[s, i - 1, k],
                        sign(fs[s, by_month[i - 1]["origin"], k]["R"]),
                    ]
                    now = [*path[s, i, k], sign(fs[s, t, k]["R"])]
                    assert (
                        r["before"] == prior
                        and r["current"] == now
                        and prior[-1] == -1
                        and now[-1] == 1
                    )
                    start = len(prior) - 1
                    while prior[start - 1] == -1:
                        start -= 1
                    assert r["layer"] == "NUXZBLJAR"[start]
                    third = path.get((s, i - 2, k), (None,))[0]
                    assert r["third"] == third
                    acts = {"D"}
                    if all(
                        size >= 3 and a > size / 2 and b > size / 2
                        for size, a, b in counts
                    ):
                        acts.add("P")
                        if third == 1:
                            acts.add("B")
                        if all(x == 1 for x in now):
                            acts.add("C")
                    assert set(r["actions"]) == acts
                    assert r["net"] == -sign(truth[t, k])
                    d = prod(2 * prices[j][k] + 1 for j in range(i + 1, i + 7))
                    assert r["adverse"] == (d < 2000**6) - (d > 2000**6)
                compare(q, seq, keys, fs, s, truth, rows)
                paired[group, tag].extend(rows.values())
    for (group, tag), data in paired.items():
        for z in doc["publication_proxy"].values():
            assert z[group][tag]["paired"] == combine(data)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
