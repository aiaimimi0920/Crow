"""Replay all new-project votes from dated disclosures and original settlement ticks."""

import json
import os
from collections import Counter, defaultdict
from datetime import date, timedelta
from hashlib import sha256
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
from tests.analysis.test_city_resale_streakjoint_replay import LAST as PARENT
from tests.analysis.test_city_resale_streakjoint_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER
from tests.analysis.test_city_resale_streaklease_replay import controls

LAST = "city-resale-landentry-20261216-v1.json"
SHA = "be9dd7f8920c3eec48227880708251b8606f5a9ad1b8da3f2086b5217c7db9d8"
SHEET = "docs/analysis/six-month/CITY_RESALE_LANDENTRY_SOURCES_20261216.json"


def sheet(doc, name):
    body = (ROOT.parents[1] / name).read_bytes()
    assert sha256(body).hexdigest() == doc["sources"][name]
    return json.loads(body)


def news(windows, data, delay):
    arrivals = defaultdict(list)
    for tag, info in data.items():
        by_month = {ix(d): set(r["cities"]) for d, r in info["reports"].items()}
        assert len(by_month) == len(info["reports"])
        for d, r in info["reports"].items():
            pub = date.fromisoformat(d) + timedelta(days=delay)
            eligible = [
                w["origin"] for w in windows if date.fromisoformat(w["issued_on"]) > pub
            ]
            if not eligible:
                continue
            entries = [
                k
                for k in r["cities"]
                if all(
                    j in by_month and k not in by_month[j]
                    for j in range(ix(d) - 6, ix(d))
                )
            ]
            arrivals[min(eligible)].append([tag, d, r["cities"], entries])
    return dict(arrivals)


def check_stats(rows, values):
    assert len(rows) == values["n"]
    for field in ("net", "adverse", "delta"):
        assert fsum(x[field] for x in rows) == pytest.approx(values[field], abs=1e-8)
    years = Counter()
    spaced = []
    for r in rows:
        years[r["origin"][:4]] += r["net"]
        if not any(
            x["city"] == r["city"] and ix(r["origin"]) - ix(x["origin"]) < 6
            for x in spaced
        ):
            spaced.append(r)
    assert sum(x["net"] for x in spaced) == values["spaced"]
    assert values["net"] - max([0, *years.values()]) == values["drop_year"]


def check_group(stage, windows, keys, events, calls, labels, prices, result):
    moves = {}
    groups = defaultdict(list)
    samples = defaultdict(list)
    for w in windows:
        t = w["origin"]
        for k in keys:
            f = calls[stage, t, k]
            y = labels[t, k]
            fresh = {a for a, _, v, _ in events.get(t, []) if k in v}
            new = {a for a, _, _, v in events.get(t, []) if k in v}
            recent = {
                a
                for d, rows in events.items()
                if ix(t) - 2 <= ix(d) <= ix(t)
                for a, _, v, _ in rows
                if k in v
            }
            flags = ""
            if fresh and sign(f["R"]) < 0:
                flags = (
                    ("P" if new else "")
                    + "B"
                    + ("C" if len(recent) >= 2 else "")
                    + ("D" if new and sign(f["J"]) == 1 else "")
                )
                moves[t, k] = (flags, sorted(fresh), sorted(new))
                groups[t, sign(f["J"])].append((sign(y), bool(new)))
            for a in "RJAPBCD":
                v = -f["R"] / 2 if a in flags else f[a] if a in "JAR" else f["R"]
                samples[a].append((sign(v) == sign(y), bool(sign(v)), abs(v - y)))
    rows = result["ledger"]
    assert len(rows) == len(moves)
    for r in rows:
        t, k = r["origin"], r["city"]
        assert moves.pop((t, k)) == (r["actions"], r["fresh"], r["return"])
        y = labels[t, k]
        f = calls[stage, t, k]["R"]
        assert r["net"] == sign(y) and r["delta"] == pytest.approx(
            abs(y + f / 2) - abs(y - f), abs=1e-8
        )
        assert r["adverse"] == sign(
            prod(2 * prices[ix(t) + j][k] - 1 for j in range(1, 7)) - 2000**6
        )
    controls(groups, {**result["controls"], "pool": len(rows)})
    for a in "PBCD":
        check_stats([r for r in rows if a in r["actions"]], result["audit"][a])
        for series, arms in result["issuer"].items():
            if a in arms:
                check_stats(
                    [
                        r
                        for r in rows
                        if a in r["actions"]
                        and series in r["fresh" if a == "B" else "return"]
                    ],
                    arms[a],
                )
    for dur in ("all", "recent"):
        n = (70 if dur == "recent" else len(windows)) * len(keys)
        assert result[dur]["n"] == n
        for a, v in samples.items():
            hits, coverage, loss = zip(*v[-n:], strict=True)
            assert result[dur]["scores"][a] == {
                "hits": sum(hits),
                "coverage": sum(coverage),
                "mae": pytest.approx(fsum(loss) / n, abs=1e-9),
            }


def verify(doc, data):
    panel, dates, prices = context(doc)
    _, calls = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        for delay in ("0", "7"):
            result = doc["publication_proxy"][stage][delay]
            events = news(g["windows"], data, int(delay))
            assert events == result["events"]
            for group, r in result["groups"].items():
                windows = g["windows"][0 if group == "primary" else 19 :]
                check_group(
                    stage, windows, g["groups"][group], events, calls, labels, prices, r
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_landentry():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    data = sheet(doc, SHEET)
    assert {k: len(v["reports"]) for k, v in data.items()} == {"vk": 157, "cm": 122}
    verify(doc, data)


@pytest.mark.skipif(not os.getenv("CROW_PROJECT_REPORTS"), reason="requires originals")
def test_landentry_sources():
    from scripts.analysis.city_resale_landentry_source import extract

    assert extract(Path(os.environ["CROW_PROJECT_REPORTS"])) == sheet(
        load(LAST, SHA), SHEET
    )
