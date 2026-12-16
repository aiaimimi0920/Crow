"""Direct reconstruction by integer month, including cumulative sales and local votes."""

import os
from collections import defaultdict
from datetime import date, timedelta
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
from tests.analysis.test_city_resale_landentry_replay import LAST as ENTRY
from tests.analysis.test_city_resale_landentry_replay import check_stats, sheet
from tests.analysis.test_city_resale_landpoly_replay import LAST as PARENT
from tests.analysis.test_city_resale_landpoly_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-landorders-20261216-v1.json"
SHA = "cf03f48c33f936b69d453378878bc8e3d4f2dde44450a442bb98ffd9a1d3d734"
SHEET = "docs/analysis/six-month/CITY_RESALE_LANDORDERS_SOURCES_20261216.json"


def series(doc):
    by_firm = {}
    for tag, q in sheet(doc, SHEET).items():
        by_firm[tag] = {}
        prev = None
        for d, r in sorted(q["reports"].items()):
            assert ix(d) == ix(r["month"]) + 1
            gaps = None
            if prev and not r["month"].endswith("-01"):
                gaps = []
                for i in range(2):
                    y = r["ytd"][i] - prev["ytd"][i] - r["sales"][i]
                    radius = (
                        r["precision"][i] + prev["precision"][i] + r["step"][i]
                    ) / 2
                    gaps.append(0 if abs(y) <= radius else y)
            assert gaps == r["discrepancy"]
            by_firm[tag][ix(r["month"])] = (d, r["sales"], bool(gaps and any(gaps)))
            prev = r
    assert sum(map(len, by_firm.values())) == 451
    return by_firm


def states(windows, books, mode, early, poly, official):
    out = {}
    shift = 7 if mode == "7" else 0
    sources = defaultdict(set)
    for book in (early, poly):
        for t, rows in book[str(shift)]["events"].items():
            for firm, _, cities, _ in rows:
                sources[ix(t), "ps" if firm == "poly" else firm].update(cities)
    for w in windows:
        t = w["origin"]
        now = ix(t)
        firms = {}
        local = set()
        for name, data in books.items():
            months = [now - j for j in (3, 2, 1, 15, 14, 13)]
            if name == mode or not all(i in data for i in months):
                continue
            entries = [data[i] for i in months]
            days = [
                str(date.fromisoformat(d) + timedelta(days=shift))
                for d, _, _ in entries
            ]
            if (
                any(d >= w["issued_on"] for d in days)
                or mode == "clean"
                and any(v for _, _, v in entries)
            ):
                continue
            x, y = [
                [
                    sum(row[1][k] for row in block)
                    for block in (entries[:3], entries[3:])
                ]
                for k in (0, 1)
            ]
            firms[name] = {
                "day": max(days),
                "area": x,
                "money": y,
                "both": x[0] > x[1] and y[0] > y[1],
                "price": y[0] * x[1] > y[1] * x[0],
            }
            for i in range(now - 2, now + 1):
                local.update(sources[i, name])
        d = official.get(now - 1)
        out[t] = {
            "firms": firms,
            "local": sorted(local),
            "official": d,
            "status": "missing"
            if not d
            else "early"
            if w["issued_on"] <= d
            else "known",
        }
    return out


def verify(stage, windows, keys, forecasts, labels, prices, info, z):
    actual = {(r["origin"], r["city"]): r for r in z["ledger"]}
    assert len(actual) == len(z["ledger"])
    monthly = []
    for w in windows:
        t = w["origin"]
        v = info[t]
        if len(v["firms"]) < 2 or any(not r["both"] for r in v["firms"].values()):
            continue
        buckets = [[], []]
        for k in keys:
            f = forecasts[stage, t, k]
            if sign(f["R"]) != -1:
                continue
            r = actual.pop((t, k))
            flags = {"B"}
            if k in v["local"]:
                flags.add("D")
            if sign(f["J"]) > 0:
                flags.add("P")
                if all(q["price"] for q in v["firms"].values()):
                    flags.add("C")
            assert set(r["actions"]) == flags and r["status"] == v["status"]
            y = labels[t, k]
            assert sign(y) == r["net"]
            assert r["delta"] == pytest.approx(
                abs(y + f["R"] / 2) - abs(y - f["R"]), abs=1e-8
            )
            assert r["adverse"] == sign(
                prod(2 * prices[ix(t) + j][k] - 1 for j in range(1, 7)) - 2000**6
            )
            buckets[int("D" in flags)].append(sign(y))
        other, local = buckets
        if local and other:
            gap = fsum(a - b for a in local for b in other) / len(other)
            monthly.append([t, len(local), len(other), gap])
    assert not actual
    for a, b in zip(monthly, z["local_contrast"]["months"], strict=True):
        assert a[:3] == b[:3] and a[3] == pytest.approx(b[3])
    assert z["local_contrast"]["edge"] == pytest.approx(fsum(r[-1] for r in monthly))
    for a in "PBCD":
        rows = [r for r in z["ledger"] if a in r["actions"]]
        check_stats(rows, z["audit"][a])
        check_stats([r for r in rows if r["status"] == "early"], z["early"][a])
        for tag, i in (("all", 0), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= windows[i]["origin"]]
            s = z[tag]["scores"]
            assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in subset)
            assert s[a]["coverage"] == s["R"]["coverage"]
            delta = fsum(r["delta"] for r in subset) / (len(windows[i:]) * len(keys))
            assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(delta, abs=1e-9)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_landorders():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel, dates, prices = context(doc)
    books = series(doc)
    _, forecasts = plans(panel, read(LAYER)["publication_proxy"])
    official = {
        ix(r["observation_month"]): r["public_by_day"]
        for r in read("city-resale-pipeline-source-20261214-v1.json")["sources"]
    }
    early = read(ENTRY)["publication_proxy"]
    poly = read(PARENT)["publication_proxy"]
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        for mode in ("0", "7", "clean", "ps", "cm", "vk"):
            record = doc["publication_proxy"][stage][mode]
            info = states(
                g["windows"], books, mode, early[stage], poly[stage]["public"], official
            )
            assert info == record["states"]
            for key, r in record["groups"].items():
                windows = g["windows"][0 if key == "primary" else 19 :]
                verify(
                    stage, windows, g["groups"][key], forecasts, labels, prices, info, r
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not os.getenv("CROW_PROJECT_REPORTS"), reason="requires originals")
def test_landorders_sources():
    from scripts.analysis.city_resale_landorders_source import extract

    assert extract(Path(os.environ["CROW_PROJECT_REPORTS"])) == sheet(
        load(LAST, SHA), SHEET
    )
