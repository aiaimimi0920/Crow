import json
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from math import prod
from pathlib import Path
from statistics import mean, median

import pytest

from tests.analysis.test_city_resale_bearpath_replay import totals
from tests.analysis.test_city_resale_devgap_replay import LAST as PARENT
from tests.analysis.test_city_resale_devgap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_devquote_replay import (
    CACHE,
    data,
    verify_metrics,
    verify_pairs,
)
from tests.analysis.test_city_resale_devquote_replay import LAST as OLD
from tests.analysis.test_city_resale_devquote_replay import SHA as OLD_SHA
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

LAST = "city-resale-devflow-20261216-v1.json"
SHA = "318ea18a5f97cc3d5f390c8d3e14c42c4bd5fd2d47ba27805bd053bd2c999009"


KEYS = ("primary", "other48", "market16")


def source(doc):
    name = "docs/analysis/six-month/CITY_RESALE_DEVFLOW_SOURCES_20261216.json"
    b = (ROOT.parents[1] / name).read_bytes()
    assert sha256(b).hexdigest() == doc["sources"][name]
    return json.loads(b)["values"]


@pytest.mark.skipif(
    not CACHE or not (ROOT / LAST).exists(),
    reason="requires original developer quotes and receipt",
)
def test_daily_range_and_volume():
    doc = load(LAST, SHA)
    bars = source(doc)
    _, src = data(doc)
    assert bars.keys() == {k for k, v in src.items() if v["eligible"]}
    for code, days in bars.items():
        sym = ("sh" if code.startswith("6") else "sz") + code
        agg = defaultdict(list)
        for d, row in days.items():
            agg[d[:7]].append(row)
        for tag, meta in src[code]["raw"].items():
            raw = (Path(CACHE) / (code + "-" + tag + ".json")).read_bytes()
            assert sha256(raw).hexdigest() == meta["sha256"]
            freq = "month" if tag == "month" else "day"
            for d, _, _, h, l, v, *_ in json.loads(raw)["data"][sym][freq]:
                want = [Fraction(x) * 100 for x in (h, l, v)]
                if tag == "month":
                    highs, lows, volumes = zip(*agg[d[:7]], strict=True)
                    assert want == [max(highs), min(lows), sum(volumes)]
                else:
                    assert days[d] == want
        assert days.keys() == src[code]["cents"].keys()


def features(src, bars, sessions, complete):
    by = defaultdict(list)
    for code, days in bars.items():
        k = src[code]["candidate"]
        if k not in complete:
            continue
        v = [days[d][2] for d in sessions]
        c = [src[code]["cents"][d][1] for d in sessions]
        o = [src[code]["cents"][d][0] for d in sessions]
        x = [
            Fraction(close - days[d][1], days[d][0] - days[d][1]) * 2 - 1
            if days[d][0] != days[d][1]
            else Fraction()
            for d, close in zip(sessions, c, strict=True)
        ]
        change = [(a > b) - (a < b) for a, b in zip(c, o, strict=True)]
        by[k].append(
            [
                sum(a * b for a, b in zip(x, v, strict=True)) / sum(v),
                mean(x),
                Fraction(sum(a * b for a, b in zip(change, v, strict=True)), sum(v)),
            ]
        )
    return {
        k: [median(col) for col in zip(*vals, strict=True)] for k, vals in by.items()
    }


def verify_rank(z, gap, s, truth, fs, boards):
    for name in ("all", "other"):
        data = defaultdict(dict)
        for group in KEYS:
            for r in gap[group]["repeat"]["ledger"]:
                t, k = r["origin"], r["city"]
                if r["peer"] is not None and (name == "all" or k != "北京"):
                    data[t][k] = [*boards[t][k][:2], r["quarter"], fs[s, t, k]["R"]]
        rows = []
        for t, values in sorted(data.items()):
            diffs = []
            for k, v in values.items():
                for j, b in values.items():
                    if truth[t, k] > 0 > truth[t, j]:
                        diffs.append(
                            [
                                int(x > y) + 0.5 * int(x == y)
                                for x, y in zip(v, b, strict=True)
                            ]
                        )
            if diffs:
                rows.append(
                    [
                        t,
                        len(diffs),
                        [sum(col) / len(col) for col in zip(*diffs, strict=True)],
                    ]
                )
        ref = z["ranking"][name]
        assert len(rows) == ref["months"] and sum(r[1] for r in rows) == ref["pairs"]
        assert rows == ref["monthly"]
        assert ref["accuracy"] == pytest.approx(
            [sum(r[2][i] for r in rows) / len(rows) for i in range(4)]
        )
        assert ref["min_gap"] == pytest.approx(
            min(
                mean(v[0] - v[1] for t, n, v in rows if t[:4] != year)
                for year in {r[0][:4] for r in rows}
            )
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_devflow():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["inputs"][OLD] == OLD_SHA
    parent = load(PARENT, PARENT_SHA)["publication_proxy"]
    original = load(OLD, OLD_SHA)["publication_proxy"]
    days, src = data(doc)
    bars = source(doc)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        boards = {}
        for i, w in enumerate(g["windows"][20:], 20):
            t = w["origin"]
            prev = g["windows"][i - 1]["issued_on"]
            q = original[s]["quotes"][t]
            sessions = [d for d in days if prev <= d < w["issued_on"]]
            assert sessions == q["sessions"]
            boards[t] = features(src, bars, sessions, q["votes"])
        verify_rank(z, parent[s], s, truth, fs, boards)
        for group in KEYS:
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            q = z[group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            before = {(r["origin"], r["city"]): r for r in original[s][group]["ledger"]}
            assert rows.keys() == before.keys() and len(rows) == len(q["ledger"])
            for (t, k), r in rows.items():
                prev = before[t, k]
                assert all(
                    r[a] == prev[a]
                    for a in (
                        "issued",
                        "forecast",
                        "month",
                        "stage",
                        "weak",
                        "adverse",
                        "net",
                    )
                )
                assert r["prior"] == ("P" in prev["actions"]) and r["net"] == sign(
                    truth[t, k]
                )
                d = (
                    prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                assert r["adverse"] == (d > 0) - (d < 0)
                b = boards[t]
                acts = set()
                if k in b:
                    assert r["score"] == pytest.approx(b[k])
                    for i, a in enumerate("PBC"):
                        if b[k][i] > max(
                            0, median(v[i] for j, v in b.items() if k != j)
                        ):
                            if a == "P":
                                acts.add("D")
                            if r["weak"]:
                                acts.add(a)
                else:
                    assert r["score"] is None
                assert set(r["actions"]) == acts
            verify_metrics(q, s, seq, keys, rows, fs, truth)
            for name, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                assert q[name]["daily"] == original[s][group][name]["scores"]["P"]
                for j, want in q[name]["overlap"].items():
                    assert want == totals(
                        [
                            r
                            for (t, k), r in rows.items()
                            if t >= batch[0]
                            and (r["prior"], "P" in r["actions"])
                            == (j != "new", j != "old")
                        ]
                    )
            groups[group].extend(rows.values())
    verify_pairs(groups, doc["publication_proxy"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
