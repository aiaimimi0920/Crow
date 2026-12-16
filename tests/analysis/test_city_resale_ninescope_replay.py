"""Independently pair correct calls against rescuable misses in each partition."""

from collections import Counter, defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_ninejoint_replay import LAST as PARENT
from tests.analysis.test_city_resale_ninejoint_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_nineturn_replay import sequence, weekly

LAST = "city-resale-ninescope-20261216-v1.json"
SHA = "015f8f2d4b0944896ced5f3fc2d64e6c670fe9de543191577f96791d865e45e9"


def check_bins(cells, record):
    changed = []
    gain = 0
    for part in cells.values():
        hits = [y for y, f in part if sign(y) == sign(f)]
        misses = [y for y, f in part if sign(y) == -sign(f)]
        while hits and misses:
            hits.pop()
            misses.pop()
        if misses:
            gain += len(misses)
            changed.extend(abs(y + f / 2) - abs(y - f) for y, f in part)
    assert record["net"] == gain and record["changed"] == len(changed)
    assert abs(record["delta"] - fsum(changed)) < 1e-10


def audit_group(z, g, key, prices):
    base = defaultdict(list)
    totals = defaultdict(list)
    for i, w in enumerate(g["windows"]):
        if i < 19 and key != "primary":
            continue
        t = w["origin"]
        values = {}
        for k in g["groups"][key]:
            y = (prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18) / 10**16
            forecasts = w["cities"][k]["forecast_pct"]
            values[k] = (y, forecasts["A"])
            for arm in "JA":
                f = forecasts[arm]
                row = (sign(f) == sign(y), sign(f) != 0, abs(y - f))
                base["all", arm].append(row)
                if i >= 105:
                    base["recent", arm].append(row)
        if ix(t) < ix("2020-01"):
            continue
        clock = z["availability"][t]
        scope = ("early" if ix(t) < ix("2022-01") else "late") + "_" + clock["scope"]
        for name, old in (("rise", -1), ("fall", 1)):
            q = z["detail"][key][t][name]
            eligible = {k: p for k, p in values.items() if sign(p[1]) == old}
            assert q["eligible"] == len(eligible)
            local = defaultdict(list)
            for k, pair in eligible.items():
                local[sign(prices[ix(w["reference_month"])][k] - 1000)].append(pair)
            check_bins({0: list(eligible.values())}, q["national"])
            check_bins(local, q["local"])
            check_bins({k: [p] for k, p in eligible.items()}, q["individual"])
            totals[scope + "_all", name].append(q)
            if abs(ix(t) - ix("2021-06")) >= 6:
                totals[scope + "_outside", name].append(q)
    for (tag, arm), rows in base.items():
        ref = z["baseline"][key][tag][arm]
        hits, n, errors = zip(*rows, strict=True)
        assert ref["hits"] == sum(hits) and ref["directional_n"] == sum(n)
        assert ref["coverage"] == pytest.approx(sum(n) / len(n))
        assert abs(fsum(errors) / len(errors) - ref["mae_pp"]) < 1e-10
    for scope, entries in z["summary"][key].items():
        for name, r in entries.items():
            rows = totals[scope, name]
            assert (
                len(rows) == r["months"]
                and sum(x["eligible"] for x in rows) == r["eligible"]
            )
            for level in ("national", "local", "individual"):
                measures = [x[level] for x in rows]
                q = r[level]
                assert q["positive_months"] == sum(x["net"] > 0 for x in measures)
                assert q["changed"] == sum(x["changed"] for x in measures)
                assert abs(q["delta"] - fsum(x["delta"] for x in measures)) < 1e-10
                gains = sorted(x["net"] for x in measures)
                assert (q["net"], q["drop"]) == (sum(gains), sum(gains[:-1]))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_scope_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    valid = weekly(doc)

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    for stage, g in read("city-resale-dissentrank-20261216-v1.json")[
        "publication_proxy"
    ].items():
        z = doc["publication_proxy"][stage]
        expected = {}
        for w in g["windows"]:
            t, day = w["origin"], w["issued_on"]
            if ix(t) < ix("2020-01"):
                continue
            assert ix(w["reference_month"]) == max(
                j for j, stamp in dates.items() if stamp <= day
            )
            assert day == (t if stage == "initial" else dates[ix(t) - 1])
            wave = sequence(valid, day)
            ids = wave["ids"] if wave else []
            expected[t] = {
                "ids": ids,
                "scope": {0: "absent", 4: "full"}.get(len(ids), "short"),
            }
        assert len(expected) == 76 and expected == z["availability"]
        assert Counter(x["scope"] for x in expected.values())["full"] == 28
        for key in ("primary", "other48", "market16"):
            assert z["detail"][key].keys() == expected.keys()
            audit_group(z, g, key, prices)
    assert (
        doc["oracle_only"]
        and not doc["passed"]
        and doc["verified_forecast_accuracy"] is None
    )
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
