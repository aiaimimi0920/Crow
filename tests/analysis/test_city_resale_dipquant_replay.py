"""Count one-step prints and verify loss and counterpart choices from calendar data."""

from math import fsum

import pytest

from tests.analysis.test_city_resale_dipphase_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipphase_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import ROOT, context, ix, load, outcomes
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-dipquant-20261216-v1.json"
SHA = "1cc1ee627aa86ca15c30ecb4c3570cb1d0344c5df88aa3db361d8ea19a6271a5"


def check(rows, v):
    assert len(rows) == v["n"]
    for field in ("net", "adverse"):
        assert sum(r[field] for r in rows) == v[field]


def verify(rows, v):
    for a in "PBCD":
        selected = sorted(
            [r for r in rows if a in r["actions"]], key=lambda r: r["origin"]
        )
        check_stats(selected, v["audit"][a])
        if "all" in v:
            for tag in ("all", "recent"):
                part = [
                    r for r in selected if tag == "all" or r["origin"][:7] >= "2020-07"
                ]
                s = v[tag]["scores"]
                assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in part)
                assert s[a]["coverage"] == s["R"]["coverage"]
                assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                    fsum(r["delta"] for r in part) / v[tag]["n"], abs=1e-9
                )
    for k, b in v["bins"].items():
        check([r for r in rows if r["bin"] == k], b)
    active = [r for r in rows if r["ticks"][-1] == 999]
    for k, w in (("keep", 1), ("half", 0.5), ("flip", -0.5), ("full", -1)):
        assert sum(
            abs(r["actual"] - r["forecast"] * w) for r in active
        ) == pytest.approx(v["loss"][k])
    check([r for r in active if not r["prior"]], v["fresh"])
    check([r for r in active if r["origin"][:4] != "2014"], v["without_2014"])
    check(
        [
            r
            for r in active
            if r["city"] not in {"北京", "成都", "南昌"}
            and r["origin"][:4] != "2019"
            and r["origin"][:7] < "2025-12"
        ],
        v["outside"],
    )
    for i, phase in enumerate(v["phases"]):
        check([r for r in active if (ix(r["origin"]) - ix("2010-01")) % 6 == i], phase)
    assert v["perturb"] == {"1000": 0, "998": 0}
    deep = [r for r in rows if r["ticks"][-1] <= 998]
    for mode, c in v["matched"].items():
        pairs = []
        for r in active:
            if mode == "same":
                others = [
                    q
                    for q in deep
                    if q["group"] == r["group"] and q["origin"] == r["origin"]
                ]
            else:
                others = sorted(
                    [
                        q
                        for q in deep
                        if q["city"] == r["city"]
                        and ix(q["origin"]) + 6 <= ix(r["origin"])
                    ],
                    key=lambda q: q["origin"],
                )[-1:]
            if others:
                pairs.append(
                    [
                        r["origin"],
                        r["city"],
                        r["net"],
                        sum(q["net"] for q in others) / len(others),
                        len(others),
                    ]
                )
        assert pairs == c["pairs"] and c["n"] == len(pairs)
        assert sum(p[2] for p in pairs) == c["own"]
        assert sum(p[3] for p in pairs) == pytest.approx(c["other"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipquant():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    issues = {}
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        pooled = []
        for key in ("primary", "other48", "market16"):
            ref = source["publication_proxy"][stage][key]
            donors = g["groups"]["market16" if key == "other48" else "other48"]
            for q, r in zip(ref["ledger"], z[key]["ledger"], strict=True):
                for f in (
                    "origin",
                    "city",
                    "issued",
                    "prior",
                    "month",
                    "net",
                    "delta",
                    "adverse",
                ):
                    assert r[f] == q[f]
                t, k = r["origin"], r["city"]
                assert r["group"] == key and k not in donors
                m = ix(t) - (1 if stage == "revision" else 2)
                assert max(dates[j] for j in range(m - 2, m + 1)) <= r["issued"]
                a, b, c = [prices[j][k] for j in range(m - 2, m + 1)]
                assert r["ticks"] == [a, b, c]
                assert r["actual"] == pytest.approx(labels[t, k], abs=1e-8)
                assert r["forecast"] == pytest.approx(forecasts[stage, t, k]["R"])
                known = all(k0 in prices[j] for k0 in donors for j in (m - 1, m))
                market = (
                    [sum(prices[j][k0] > 1000 for k0 in donors) for j in (m - 1, m)]
                    if known
                    else None
                )
                assert market == r["market"]
                assert r["bin"] == {998: "two", 999: "one", 1000: "flat"}.get(
                    c, "deep" if c < 998 else "up"
                )
                flags = "B" if c == 998 else ""
                if c == 999:
                    flags = "P"
                    if a > 1000 and b > 1000:
                        flags += "C"
                    if known and market[0] <= market[1]:
                        flags += "D"
                    issues.setdefault((key, k, t), {})[stage] = r
                assert flags == r["actions"]
            verify(z[key]["ledger"], z[key])
            pooled.extend(z[key]["ledger"])
        verify(pooled, z["pooled"])
    for z in doc["publication_proxy"].values():
        for key in ("primary", "other48", "market16", "pooled"):
            sets = [d for (g, k, t), d in issues.items() if key == g or key == "pooled"]
            for mode, stages in (
                ("both", {"initial", "revision"}),
                ("initial_only", {"initial"}),
                ("revision_only", {"revision"}),
            ):
                check(
                    [next(iter(d.values())) for d in sets if d.keys() == stages],
                    z[key]["editions"][mode],
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
