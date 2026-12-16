"""Check selected and universal turn caps, including contribution concentration."""

from collections import defaultdict
from math import fsum

import pytest

from tests.analysis.test_city_resale_agecap_replay import LAST as PARENT
from tests.analysis.test_city_resale_agecap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_agepool_replay import check_interval, reconstruct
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

LAST = "city-resale-ageturn-20261216-v1.json"
SHA = "2d61d25c223f9a02ceddee70ffc92ad18298ce6911a2443dcb1fd26efd5110bf"


def impact(v, rows):
    assert v["actions"] == len(rows)
    assert v["months"] == len({r["origin"] for r in rows})
    for a in "RH":
        assert v[a] == pytest.approx(fsum(r[a] for r in rows), abs=1e-9)


def verify(v, seq, keys, data, truth, windows):
    changes = []
    stats = defaultdict(list)
    diffs = defaultdict(list)
    for t in seq:
        for k in keys:
            f = data[t, k]
            y = truth[t, k]
            wrong = sign(y) != sign(f["R"])
            for a, x in f.items():
                stats[a].append((x != f["R"], abs(x - y), wrong, sign(x) != 0))
                assert sign(x) == sign(f["R"])
            e = {a: abs(x - y) for a, x in f.items()}
            for a in "RH":
                diffs[a, t].append(e["T"] - e[a])
            if f["T"] != f["R"]:
                w = windows[t]
                changes.append(
                    {
                        "city": k,
                        "origin": t,
                        "day": w["issued_on"],
                        "ref": w["reference_month"],
                        "matched": f["T"] == f["H"],
                        "R": e["T"] - e["R"],
                        "H": e["T"] - e["H"],
                    }
                )
    assert changes == v["rows"]
    for a, items in stats.items():
        score = v["scores"][a]
        assert score["hits"] == sum(not r[2] for r in items)
        assert score["actions"] == sum(r[0] for r in items)
        assert score["coverage"] == sum(r[3] for r in items)
        assert score["mae"] == pytest.approx(
            fsum(r[1] for r in items) / len(items), abs=1e-10
        )
        assert score["wrong_loss"] == pytest.approx(
            fsum(r[1] for r in items if r[2]), abs=1e-9
        )
    impact(v["summary"], changes)
    impact(v["same"], [r for r in changes if r["matched"]])
    impact(v["different"], [r for r in changes if not r["matched"]])
    for a in "RH":
        monthly = [fsum(diffs[a, t]) for t in seq]
        check_interval([x / len(keys) for x in monthly], v[a]["band"])
        total = fsum(monthly)
        best = min(fsum(monthly[i : i + 6]) for i in range(len(seq) - 5))
        assert v[a]["drop_six"] == pytest.approx(total - best, abs=1e-9)
        best = min(fsum(r[a] for r in changes if r["city"] == k) for k in keys)
        assert v[a]["drop_city"] == pytest.approx(total - best, abs=1e-9)
    return changes


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_ageturn():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        windows = {w["origin"]: w for w in g["windows"]}
        for group in ("primary", "other48", "market16"):
            keys = g["groups"][group]
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            book = reconstruct(s, g, fs, truth, dates, keys, donors)
            data = {}
            prev = {}
            for t, entry in book.items():
                for k in keys:
                    r = fs[s, t, k]["R"]
                    b = entry["cities"][k][2]
                    turn = sign(r) * sign(prev.get(k, 0)) == -1
                    cap = turn and abs(b) < abs(r)
                    data[t, k] = {
                        "R": r,
                        "T": b if cap else r,
                        "A": r / 2 if turn else r,
                        "H": r / 2 if cap else r,
                    }
                    prev[k] = r
            for name, seq in (
                ("all", list(book)),
                ("recent", list(book)[-70:]),
                ("late", list(book)[-52:]),
            ):
                groups[group, name].extend(
                    verify(results[s][group][name], seq, keys, data, truth, windows)
                )
    for (group, name), rows in groups.items():
        first = {}
        spaced = []
        for r in sorted(rows, key=lambda r: r["day"]):
            first.setdefault((r["city"], r["ref"]), r)
            if all(
                ix(r["origin"]) - ix(p["origin"]) >= 6
                for p in spaced
                if p["city"] == r["city"]
            ):
                spaced.append(r)
        for z in results.values():
            pair = z[group][name]["paired"]
            impact(pair["unique"], list(first.values()))
            impact(pair["spaced"], spaced)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
