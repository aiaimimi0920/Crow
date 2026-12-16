"""Count both types of turn by signed triples in an independent issue index."""

import pytest

from tests.analysis.test_city_resale_dipquant_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipquant_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_dipquant_replay import check
from tests.analysis.test_city_resale_gtv_replay import ROOT, context, load, sign
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-dipmargin-20261216-v1.json"
SHA = "2aa7815699629ea4f94a6c1b0dbb5d9b436af28fb01a1a0d81aa66fdfa1fd710"


def vote(tape, idx, k, groups, n):
    if idx < n + 1:
        return None
    data = tape[idx - n - 1 : idx + 1]
    result = []
    for group in ("joint", "market16"):
        draws = []
        for city in set(groups[group]) - {k}:
            if not all(city in row for row in data):
                return None
            values = [row[city] for row in data]
            draws.extend(tuple(values[i : i + 3]) for i in range(n))
        result.append([draws.count((-1, -1, 1)), draws.count((1, 1, -1))])
    return result


def verify(rows, v):
    for a in "PBCD":
        selected = sorted(
            [r for r in rows if a in r["actions"]], key=lambda r: r["origin"]
        )
        check_stats(selected, v["audit"][a])
        check([r for r in selected if r["origin"].startswith("2014")], v["in_2014"][a])
        if "all" in v:
            for tag in ("all", "recent"):
                part = [
                    r for r in selected if tag == "all" or r["origin"][:7] >= "2020-07"
                ]
                s = v[tag]["scores"]
                assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in part)
                assert s[a]["coverage"] == s["R"]["coverage"]
                assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                    sum(r["delta"] for r in part) / v[tag]["n"], abs=1e-9
                )
    active = [r for r in rows if "P" in r["actions"]]
    check([r for r in active if not r["prior"]], v["fresh"])
    check([r for r in active if r["origin"][:4] != "2014"], v["without_2014"])
    check(
        [
            r
            for r in active
            if r["city"] not in ("北京", "成都", "南昌")
            and r["origin"][:4] != "2019"
            and r["origin"][:7] < "2025-12"
        ],
        v["outside"],
    )
    check([r for r in active if r["current"] == [[0, 0], [0, 0]]], v["quiet"])
    check([r for r in active if r["current"] != [[0, 0], [0, 0]]], v["active"])
    assert v["half_delta"] == pytest.approx(
        sum(
            abs(r["actual"] - r["forecast"] * 0.5) - abs(r["actual"] - r["forecast"])
            for r in active
        )
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipmargin():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    panel, _, _ = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    issues = sorted(
        (w["issued_on"], s, w["origin"], list(w["cities"]))
        for s, g in panel.items()
        for w in g["windows"]
    )
    tape = [
        {k: sign(forecasts[s, t, k]["R"]) for k in keys} for _, s, t, keys in issues
    ]
    lookup = {(s, t): i for i, (_, s, t, _) in enumerate(issues)}
    for stage, g in panel.items():
        for name in ("one", "deeper"):
            z = doc["publication_proxy"][stage][name]
            pooled = []
            for key in ("primary", "other48", "market16"):
                ref = source["publication_proxy"][stage][key]
                expected = []
                for q in ref["ledger"]:
                    if q["bin"] not in (("one",) if name == "one" else ("two", "deep")):
                        continue
                    i, k = lookup[stage, q["origin"]], q["city"]
                    assert [tape[j][k] for j in (i - 2, i - 1, i)] == [1, 1, -1]
                    a, b = [vote(tape, i, k, g["groups"], width) for width in (1, 3)]
                    flags = ""
                    if a:
                        up, down = map(sum, zip(*a, strict=True))
                        if min(p - q0 for p, q0 in a) >= 0:
                            flags += "P"
                        if b and min(p - q0 for p, q0 in b) >= 0:
                            flags += "B"
                        if up > down:
                            flags += "C"
                        if down == 0:
                            flags += "D"
                    expected.append(
                        dict(q, current=a, three=b, signals=flags, actions=flags)
                    )
                assert z[key]["ledger"] == expected
                verify(expected, z[key])
                pooled.extend(expected)
            verify(pooled, z["pooled"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
