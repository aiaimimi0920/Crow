"""Direct replay of both directions from the R tape and original price prints."""

from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_dipfactor_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipfactor_replay import SHA as PARENT_SHA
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

LAST = "city-resale-dipmirror-20261216-v1.json"
SHA = "e5cbbb821a05354ef5bde46a506d8087a9f104be5d79279c60a7cb5188bf3405"


def derive(panel, fs, prices):
    groups = panel["initial"]["groups"]
    pools = [set(groups[s]) for s in ("joint", "market16")]
    all_names = pools[0] | pools[1]
    result = {}
    issues = []
    for i in range(175):
        for s in ("initial", "revision"):
            w = panel[s]["windows"][i]
            t = w["origin"]
            issues.append((s, t))
            if len(issues) < 3 or not all(
                all_names == panel[a]["windows"][ix(u) - ix("2011-10")]["cities"].keys()
                for a, u in issues[-3:]
            ):
                continue
            sides = {}
            for k in all_names:
                triple = [sign(fs[a, u, k]["R"]) for a, u in issues[-3:]]
                if triple in ([1, 1, -1], [-1, -1, 1]):
                    sides[k] = triple[-1]
            for k, h in sides.items():
                v = prices[ix(t) - (2 if s == "initial" else 1)][k]
                peers = sides.keys() - {k}
                counts = [sum(sides[j] for j in pool & peers) for pool in pools]
                ok = bool(peers) and max(h * x for x in counts) <= 0
                arms = set()
                if h == 1 and v >= 1002:
                    arms.add("H")
                    if not peers:
                        arms.add("Z")
                    if ok:
                        arms.update("SM")
                elif h == 1 and v == 1001 and ok:
                    arms.add("Q")
                elif h == -1 and v <= 998 and ok:
                    arms.update("SF")
                if arms:
                    result[s, t, k] = (arms, counts, len(peers), v)
    return result


def verify(r, tag, dates, keys, fs, s, truth):
    q = r[tag]
    for a in "SMFHQZ":
        rows = [x for x in r["ledger"] if a in x["actions"] and x["origin"] >= dates[0]]
        selected = {(x["origin"], x["city"]) for x in rows}
        stats = q["scores"][a]
        assert q["n"] == len(dates) * len(keys)
        predictions = [
            (fs[s, t, k]["R"] * (-0.5 if (t, k) in selected else 1), truth[t, k])
            for t in dates
            for k in keys
        ]
        assert stats["hits"] == sum(sign(f) == sign(y) for f, y in predictions)
        assert stats["mae"] == pytest.approx(
            fsum(abs(f - y) for f, y in predictions) / len(predictions), abs=1e-10
        )
        assert stats["coverage"] == sum(bool(sign(f)) for f, y in predictions)
        z = q["audit"][a]
        for col in ("net", "adverse", "delete"):
            assert z[col] == sum(x[col] for x in rows)
        assert z["actions"] == len(selected)
        assert z["months"] == len({t for t, k in selected})
        assert z["drop_city"] == min(
            [z["net"], *(sum(x["net"] for x in rows if x["city"] != k) for k in keys)]
        )
        for col, width in (("drop_six", 6), ("drop_24", 24)):
            assert z[col] == min(
                [
                    z["net"],
                    *(
                        sum(
                            x["net"]
                            for x in rows
                            if x["origin"] not in dates[j : j + width]
                        )
                        for j in range(len(dates) - width + 1)
                    ),
                ]
            )
        assert z["phases"] == [
            sum(x["net"] for x in rows if (ix(x["origin"]) - ix(dates[0])) % 6 == j)
            for j in range(6)
        ]
        outside = [
            x["net"]
            for x in rows
            if min(abs(ix(x["origin"]) - ix(m)) for m in ("2020-12", "2022-12")) >= 6
        ]
        assert z["outside"] == [len(outside), sum(outside)]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipmirror():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    expected = derive(panel, fs, prices)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in ("primary", "other48", "market16"):
            keys = g["groups"][group]
            r = doc["publication_proxy"][s][group]
            for x in r["ledger"]:
                t, k = x["origin"], x["city"]
                assert k in keys
                assert (
                    set(x["actions"]),
                    x["votes"],
                    x["active"],
                    x["tick"],
                ) == expected.pop((s, t, k))
                f = fs[s, t, k]["R"]
                assert f == x["forecast"]
                h = sign(f)
                v = [prices[ix(t) + j][k] for j in range(1, 7)]
                assert x["net"] == -h * sign(truth[t, k])
                assert x["adverse"] == -h * sign(prod(2 * r + h for r in v) - 2000**6)
                assert x["delete"] == -h * sign(
                    prod(sorted(v, reverse=h < 0)[1:]) - 1000**5
                )
            months = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            verify(r, "all", months, keys, fs, s, truth)
            verify(r, "recent", months[-70:], keys, fs, s, truth)
    assert not expected
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
