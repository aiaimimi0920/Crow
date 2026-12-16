"""Check both disclosed universes, opposite project votes, and exact time matches."""

import os
from collections import defaultdict
from math import fsum, prod
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_landentry_replay import LAST as PARENT
from tests.analysis.test_city_resale_landentry_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_landentry_replay import (
    check_group,
    check_stats,
    news,
    sheet,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-landpoly-20261216-v1.json"
SHA = "8488c3859b617dc87bf3e74cfdcbd3fce8594d2d109432b1d1ac644ad975572c"
SHEET = "docs/analysis/six-month/CITY_RESALE_LANDPOLY_SOURCES_20261216.json"


def pool(rows):
    return {
        (t, k)
        for t, events in rows.items()
        for _, _, cities, _ in events
        for k in cities
    }


def check_pair(samples, stats):
    blocks = []
    for (t, j, h), values in samples.items():
        yes = [v for active, v in values if active]
        no = [v for active, v in values if not active]
        if not yes or not no:
            continue
        n, m = len(yes), len(no)
        gap = no.count(1) / m - yes.count(1) / n
        edge = sum(-h * (a - b) for a in yes for b in no) / m
        blocks.append([t, j, h, n, m, gap, edge])
    assert len(blocks) == len(stats["strata"])
    for a, b in zip(sorted(blocks), sorted(stats["strata"]), strict=True):
        assert a[:5] == b[:5] and a[5:] == pytest.approx(b[5:])
    assert sum(x[3] for x in blocks) == stats["matched"]
    assert fsum(x[6] for x in blocks) == pytest.approx(stats["edge"])
    assert fsum(x[3] * x[5] for x in blocks) == pytest.approx(stats["up_gap"])


def check_extra(stage, windows, keys, active, peers, calls, labels, prices, result):
    groups = {a: defaultdict(list) for a in "PB"}
    actual = {(r["origin"], r["city"]): r for r in result["ledger"]}
    assert len(actual) == len(result["ledger"])
    for w in windows:
        t = w["origin"]
        for k in keys:
            f = calls[stage, t, k]
            h, j = sign(f["R"]), sign(f["J"])
            if not h:
                continue
            y = labels[t, k]
            arm = "B" if h < 0 else "P"
            groups[arm][t, j, h].append(((t, k) in active, sign(y)))
            if (t, k) not in active:
                continue
            row = actual.pop((t, k))
            if (t, k) in peers and h < 0:
                arm += "CD" if j > 0 else "D"
            assert row["actions"] == arm
            assert row["net"] == -h * sign(y)
            assert row["delta"] == pytest.approx(
                abs(y + f["R"] / 2) - abs(y - f["R"]), abs=1e-8
            )
            ticks = prod(2 * prices[ix(t) + i][k] + h for i in range(1, 7))
            assert row["adverse"] == -h * sign(ticks - 2000**6)
    assert not actual
    for a, g in groups.items():
        check_pair(g, result["matched"][a])
    for a, r in result["audit"].items():
        rows = [x for x in result["ledger"] if a in x["actions"]]
        check_stats(rows, r)
        for tag, start in (("all", 0), ("recent", -70)):
            q = result[tag]["scores"]
            subset = [x for x in rows if x["origin"] >= windows[start]["origin"]]
            assert q[a]["hits"] == q["R"]["hits"] + sum(x["net"] for x in subset)
            assert q[a]["coverage"] == q["R"]["coverage"]
            delta = fsum(x["delta"] for x in subset) / (
                len(keys) * len(windows[start:])
            )
            assert q[a]["mae"] == pytest.approx(q["R"]["mae"] + delta)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_landpoly():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    parent = load(PARENT, PARENT_SHA)["publication_proxy"]
    records = sheet(doc, SHEET)["poly"]["reports"]
    assert len(records) == 167 and sum(r["projects"] for r in records.values()) == 1315
    panel, dates, prices = context(doc)
    _, calls = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for tag, field in (("all", "cities"), ("public", "open")):
            data = {
                "poly": {
                    "reports": {
                        d: {"cities": sorted(r[field])} for d, r in records.items()
                    }
                }
            }
            for delay in ("0", "7"):
                events = news(g["windows"], data, int(delay))
                assert z[tag][delay]["events"] == events
                peers = pool(parent[stage][delay]["events"])
                for group, r in z[tag][delay]["groups"].items():
                    windows = g["windows"][0 if group == "primary" else 19 :]
                    keys = g["groups"][group]
                    check_group(stage, windows, keys, events, calls, labels, prices, r)
                    if tag == "public":
                        check_extra(
                            stage,
                            windows,
                            keys,
                            pool(events),
                            peers,
                            calls,
                            labels,
                            prices,
                            z[delay][group],
                        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not os.getenv("CROW_PROJECT_REPORTS"), reason="requires originals")
def test_landpoly_sources():
    from scripts.analysis.city_resale_landpoly_source import extract

    assert extract(Path(os.environ["CROW_PROJECT_REPORTS"])) == sheet(
        load(LAST, SHA), SHEET
    )
