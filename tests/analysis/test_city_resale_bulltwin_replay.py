from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_bullmix_replay import LAST as PARENT
from tests.analysis.test_city_resale_bullmix_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bullrelease_replay import expected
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

LAST = "city-resale-bulltwin-20261216-v1.json"
SHA = "880a8151afec5f564eee20a2d78704ea17ff44d95d9384fd55243117aff3c831"


KEYS = ("primary", "other48", "market16")


def diagnostics(v, data):
    for a in "PBCD":
        chosen = [r for r in data if a in r["actions"]]
        assert v["outside"][a] == totals(
            [r for r in chosen if abs(ix(r["month"] + "-01") - ix("2014-03-01")) > 5]
        )
        assert [v["audit"][a][x] for x in ("n", "net", "adverse")] == totals(chosen)
    for k in ("PB", "P", "B", ""):
        assert v["swap"][k] == totals(
            [r for r in data if set(r["actions"]) & set("PB") == set(k)]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bulltwin():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    path = paths(lambda name: load(name, doc["inputs"][name]), panel)
    twins = load(
        "city-resale-votetwin-20261215-v1.json",
        "2f20a065d3875fcbf5290883dc8dbe28f8e34db8f8a00167283239d8f90c03d6",
    )["publication_proxy"]
    pairs = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        book = expected(s, g, fs, path, prices, dates)
        signs = {}
        for w, h in zip(g["windows"][19:], twins[s]["windows"][19:], strict=True):
            for name in ("origin", "issued_on", "reference_month"):
                assert w[name] == h[name]
            for k, r in h["cities"].items():
                f = r["forecast_sign"]
                j = ix(w["origin"])
                assert (f["N"], f["L"]) == (path[s, j, k][0], path[s, j, k][5])
                if k in g["groups"]["market16"]:
                    assert f["L"] == f["T"]
                signs[j, k] = {a: f[a] for a in "TLN"}
        for group in KEYS:
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            q = doc["publication_proxy"][s][group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert rows.keys() == {
                (t, k) for (t, k), v in book.items() if k in keys and v[2]
            }
            assert len(rows) == len(q["ledger"])
            for (t, k), r in rows.items():
                ref = book[t, k]
                assert (
                    r["stage"] == s
                    and r["issued"] == ref[-1]
                    and ix(r["month"] + "-01") == ref[-2]
                )
                prior, now = signs[ix(t) - 1, k], signs[ix(t), k]
                assert r["before"] == prior and r["now"] == now
                acts = {
                    a
                    for a, j in zip("PBC", "TLN", strict=True)
                    if (prior[j], now[j]) == (1, -1)
                }
                if {"P", "B"} <= acts:
                    acts.add("D")
                assert set(r["actions"]) == acts
                assert r["net"] == sign(truth[t, k])
                d = (
                    prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                assert r["adverse"] == (d > 0) - (d < 0)
            for name, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                check_scores(q[name], keys, batch, fs, s, truth, rows)
                diagnostics(q[name], [r for (t, k), r in rows.items() if t >= batch[0]])
            pairs[group].extend(rows.values())
    for group, data in pairs.items():
        for z in doc["publication_proxy"].values():
            q = z[group]
            assert q["paired"] == combine(data)
            for a in "BCD":
                assert q["other"][a] == combine(
                    [{**r, "actions": "P"} for r in data if a in r["actions"]]
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
