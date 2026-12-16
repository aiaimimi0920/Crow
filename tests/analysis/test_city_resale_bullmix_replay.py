from collections import Counter, defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_bullrelease_replay import LAST as PARENT
from tests.analysis.test_city_resale_bullrelease_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bullrelease_replay import expected
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-bullmix-20261216-v1.json"
SHA = "b9d0e7c1a7101aa76153ed6c18a3117ae747a851ad132e4545071bd8294ded56"


KEYS = ("primary", "other48", "market16")


def calendars(z, split):
    q = z["matched" if split else "calendar"]
    tabs = []
    for group in KEYS[1:]:
        data = defaultdict(list)
        for r in z[group]["ledger"]:
            data[r["origin"], r["span"] >= 6 if split else None].append(r)
        tabs.append(data)
    common = sorted(set(tabs[0]).intersection(tabs[1]))
    assert q["rows"] == [
        [t, h, totals(tabs[0][t, h]), totals(tabs[1][t, h])] for t, h in common
    ]
    for tab, v in zip(tabs, q["scores"], strict=True):
        assert v["inside"] == totals([r for j in tab if j in common for r in tab[j]])
        assert v["outside"] == totals(
            [r for j in tab if j not in common for r in tab[j]]
        )
        if common:
            assert v["mean"] == pytest.approx(
                fsum(totals(tab[j])[1] / len(tab[j]) for j in common) / len(common)
            )
        else:
            assert v["mean"] is None


def routes(s, g, fs, truth):
    out = {}
    for i, w in enumerate(g["windows"][20:], 20):
        prev = g["windows"][i - 1]
        t = w["origin"]
        for k, r in w["cities"].items():
            if prev["cities"][k]["forecast_pct"]["N"] > 0 > r["forecast_pct"]["N"]:
                category = (
                    "omitted"
                    if fs[s, prev["origin"], k]["R"] <= 0
                    else ("down", "zero", "kept")[1 + sign(fs[s, t, k]["R"])]
                )
                out[t, k] = (category, sign(truth[t, k]))
    return out


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bullmix():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    pairs = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        route = routes(s, g, fs, truth)
        base = {
            (s, ix(w["origin"]), k): (sign(r["forecast_pct"]["N"]),)
            for w in g["windows"]
            for k, r in w["cities"].items()
        }
        # Use the two endpoints only; the parent test checks every intermediate layer.
        book = expected(s, g, fs, base, prices, dates)
        for group in KEYS:
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            q = z[group]
            assert sorted(q["flows"]) == sorted(
                [t, k, f, y] for (t, k), (f, y) in route.items() if k in keys
            )
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            eligible = {
                (t, k)
                for (t, k), (f, y) in route.items()
                if k in keys and f == "down" and book[t, k][2]
            }
            assert rows.keys() == eligible and len(rows) == len(q["ledger"])
            for (t, k), r in rows.items():
                ref = book[t, k]
                assert (
                    r["stage"] == s
                    and r["issued"] == ref[-1]
                    and r["span"] == ref[0]
                    and ix(r["month"] + "-01") == ref[-2]
                )
                votes = []
                for name in ("joint", "market16"):
                    other = Counter(
                        route[t, j][0]
                        for j in g["groups"][name]
                        if j != k and (t, j) in route and route[t, j][0] != "omitted"
                    )
                    votes.append([sum(other.values()), other["kept"]])
                assert r["votes"] == votes
                acts = {"C"}
                if all(n and a > n / 2 for n, a in votes):
                    acts.add("P")
                if sum(a for n, a in votes) > sum(n for n, a in votes) / 2:
                    acts.add("B")
                if all(n > 0 and a == 0 for n, a in votes):
                    acts.add("D")
                assert set(r["actions"]) == acts
                assert r["net"] == sign(truth[t, k])
                ticks = [2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7)]
                d = prod(ticks) - 2000**6
                assert r["adverse"] == (d > 0) - (d < 0)
            for name, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[name]
                check_scores(v, keys, batch, fs, s, truth, rows)
                for f, counts in v["routing"].items():
                    data = [y for t, k, j, y in q["flows"] if t >= batch[0] and j == f]
                    assert counts == [len(data), data.count(1), data.count(-1)]
                for a, p in v["audit"].items():
                    assert [p[x] for x in ("n", "net", "adverse")] == totals(
                        [
                            r
                            for (t, k), r in rows.items()
                            if t >= batch[0] and a in r["actions"]
                        ]
                    )
            pairs[group].extend(rows.values())
        calendars(z, False)
        calendars(z, True)
    for group, data in pairs.items():
        for z in doc["publication_proxy"].values():
            assert z[group]["paired"] == combine(data)
            assert z[group]["all_paired"] == combine(
                [{**r, "actions": "P"} for r in data]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
