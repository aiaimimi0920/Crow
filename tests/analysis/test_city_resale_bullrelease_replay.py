from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearpath_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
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

LAST = "city-resale-bullrelease-20261216-v1.json"
SHA = "8c1d7d369cea41d5bafc94c32c807021ebd7b21ac87e1058500eaa0d3d477161"


KEYS = ("primary", "other48", "market16")


def expected(s, g, fs, path, prices, dates):
    out = {}
    windows = g["windows"]
    for i in range(20, len(windows)):
        w = windows[i]
        t = w["origin"]
        u = windows[i - 1]["origin"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert windows[i - 1]["issued_on"] < dates[m] <= w["issued_on"] < dates[m + 1]
        for k in w["cities"]:
            if not fs[s, u, k]["R"] > 0 > fs[s, t, k]["R"]:
                continue
            n = 0
            for prev in reversed(windows[:i]):
                if k not in prev["cities"] or fs[s, prev["origin"], k]["R"] <= 0:
                    break
                n += 1
            counts = []
            for name in ("joint", "market16"):
                peers = [
                    j for j in g["groups"][name] if j != k and fs[s, u, j]["R"] > 0
                ]
                counts.append(
                    [
                        len(peers),
                        sum(fs[s, t, j]["R"] > 0 for j in peers),
                        sum(prices[m][j] > 1000 for j in peers),
                    ]
                )
            strong = all(
                size >= 3 and a > size / 2 and b > size / 2 for size, a, b in counts
            )
            prior = [*path[s, ix(u), k], 1]
            now = [*path[s, ix(t), k], -1]
            kind = "zero"
            layer = None
            if prior[0] and now[0]:
                if prior[0] == now[0]:
                    kind = "P" if prior[0] < 0 else "B"
                    v = prior if kind == "P" else now
                    layer = "NUXZBLJAR"[
                        max(j for j in range(1, len(v)) if v[j] != v[j - 1])
                    ]
                else:
                    kind = "C" if prior[0] > 0 else "D"
            out[t, k] = (
                n,
                counts,
                strong,
                prior,
                now,
                kind,
                layer,
                kind if strong and kind != "zero" else "",
                m,
                w["issued_on"],
            )
    return out


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bullrelease():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    path = paths(lambda name: load(name, doc["inputs"][name]), panel)
    pairs = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        book = expected(s, g, fs, path, prices, dates)
        for group in KEYS:
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            for tag in ("long", "short"):
                q = doc["publication_proxy"][s][group][tag]
                rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
                eligible = {
                    (t, k)
                    for (t, k), v in book.items()
                    if k in keys and (v[0] >= 6) == (tag == "long")
                }
                assert rows.keys() == eligible and len(rows) == len(q["ledger"])
                for (t, k), r in rows.items():
                    fields = (
                        "span",
                        "counts",
                        "strong",
                        "before",
                        "current",
                        "kind",
                        "layer",
                        "actions",
                    )
                    assert (
                        *[r[x] for x in fields],
                        ix(r["month"] + "-01"),
                        r["issued"],
                    ) == book[t, k]
                    assert r["stage"] == s and r["forecast"] == fs[s, t, k]["R"]
                    assert r["net"] == sign(truth[t, k])
                    d = prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                    assert r["adverse"] == (d > 2000**6) - (d < 2000**6)
                for name, batch in (
                    ("all", seq),
                    ("recent", seq[-70:]),
                    ("late", seq[-52:]),
                ):
                    v = q[name]
                    check_scores(v, keys, batch, fs, s, truth, rows)
                    data = [r for (t, k), r in rows.items() if t >= batch[0]]
                    for a in ("P", "B", "C", "D", "zero"):
                        part = [r for r in data if r["kind"] == a]
                        assert v["unfiltered"][a] == totals(part)
                        if a in ("P", "B"):
                            assert v["layers"][a] == {
                                b: totals([r for r in part if r["layer"] == b])
                                for b in "UXZBLJAR"
                            }
                        if a != "zero":
                            audit = v["audit"][a]
                            assert [
                                audit[x] for x in ("n", "net", "adverse")
                            ] == totals([r for r in part if r["strong"]])
                pairs[group, tag].extend(rows.values())
    for (group, tag), data in pairs.items():
        for z in doc["publication_proxy"].values():
            assert z[group][tag]["paired"] == combine(data)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
