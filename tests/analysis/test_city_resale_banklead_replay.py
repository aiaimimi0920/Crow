"""Independently recover the two clocks and group shared regional alerts."""

import csv
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
from hashlib import sha256
from itertools import product

import pytest

from tests.analysis.test_city_resale_bankbook_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankbook_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bankbook_replay import books, rebuild
from tests.analysis.test_city_resale_bankyear_replay import constant
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-banklead-20261216-v1.json"
SHA = "a703a387264f2bdaf94ae84497970f8f314b2f790529320f8b2efcdb084e8513"
GEO = {
    "湖北": "武汉 宜昌 襄阳",
    "浙江": "温州 杭州 宁波",
    "湖南": "长沙 岳阳 常德",
    "福建": "厦门 福州",
    "河北": "唐山 秦皇岛 石家庄",
    "江苏": "南京 无锡 徐州 扬州",
}


def province_books(doc):
    def records(name):
        k = "docs/analysis/six-month/CITY_RESALE_" + name + "_SOURCES_20261215.csv"
        raw = (ROOT.parents[1] / k).read_bytes()
        assert sha256(raw).hexdigest() == doc["sources"][k]
        return list(csv.DictReader(raw.decode().splitlines()))

    deps = {(r["province"], r["month"]): r for r in records("PROVINCESAVE")}
    data = defaultdict(dict)
    for r in records("PROVINCEFLOW") + records("CASHGEO"):
        p, m = r["province"], r["month"]
        if "scope" not in r:
            r["scope"] = "CNY"
        elif r["status"] == "ok":
            bank = deps.pop((p, m))
            assert bank["sha256"] == (r["file_hash"] or r["article_hash"])
            r["a"], r["d"] = bank["all_deposits"], bank["deposits"]
            if not 5 < int(r["d"]) < int(r["a"]) - 10:
                r["status"] = "invalid"
        d = max(r[a] for a in ("listed", "dated", "link_day", "metadata_day"))
        assert d == r["available"] and ix(m) < ix(d)
        data[p][ix(m)] = r
    assert not deps and len(data) == 6
    assert sum(r["status"] == "ok" for b in data.values() for r in b.values()) == 789
    return data


@lru_cache(None)
def votes(nums):
    series = [[], [], [], []]
    for errors in product((-5, 5), repeat=6):
        a, b, c, x, y, z = [n + e for n, e in zip(nums, errors, strict=True)]
        for col, v in zip(
            series,
            (
                a * c * y * y - b * b * x * z,
                a * y - b * x,
                a * c - b * b,
                x * z - y * y,
            ),
            strict=True,
        ):
            col.append(v)
    return [constant(v) for v in series]


def extract(rows, at, delay, home):
    visible = {
        m: r
        for m, r in rows.items()
        if date.fromisoformat(r["available"]) + timedelta(days=delay)
        < date.fromisoformat(at)
    }
    if not visible or max(visible) < ix(at) - 2:
        return {"state": "unavailable"}
    j = max(visible)
    result = {"month": visible[j]["month"]}
    if any(j - 24 < ix(c) <= j for c in ("2023-01", "2025-01")):
        return dict(result, state="break")
    if j - 12 not in visible or j - 24 not in visible:
        return dict(result, state="missing")
    parts = [visible[j - i] for i in [0, 12, 24]]
    if any(r["status"] != "ok" for r in parts):
        return dict(result, state="invalid")
    if not all(r["scope"] == parts[0]["scope"] for r in parts):
        return dict(result, state="currency")
    keys = ("household", "d") if home else ("total", "a")
    nums = tuple(int(r[key]) for key in keys for r in parts)
    last = max(date.fromisoformat(r["available"]) for r in parts) + timedelta(
        days=delay
    )
    return dict(
        result,
        state="ready",
        scope=parts[0]["scope"],
        latest=str(last),
        ratio_votes=votes(nums),
    )


def decisions(g, dates, prices, local, banks, delay, home):
    moves = {} if banks else rebuild(g, dates, prices, local, delay)
    for w in g["windows"]:
        t = w["origin"]
        if banks:
            m = max(j for j, d in dates.items() if d <= w["issued_on"])
            for p, names in GEO.items():
                snap = extract(banks[p], w["issued_on"], delay, home)
                for k in names.split():
                    if k not in w["cities"]:
                        continue
                    f = w["cities"][k]["forecast_pct"]["A"]
                    if f * (prices[m][k] - 1000) > 0:
                        moves.setdefault(t, {})[k] = dict(snap, province=p)
        for k, r in moves.get(t, {}).items():
            f = w["cities"][k]["forecast_pct"]["A"]
            a, b, c, d = [v * f for v in r.get("ratio_votes", [0] * 4)]
            checks = (min(b, c, d) > 0, min(c, d) > 0, b > 0, max(c, d) < 0)
            r["actions"] = "".join(
                key for key, ok in zip("PBCD", checks, strict=True) if ok and a < 0
            )
    return moves


def verify_groups(z, g, labels, moves):
    for key in ("pooled", "outside_pooled"):
        by_arm = {a: defaultdict(int) for a in "PBCD"}
        for w in g["windows"]:
            t = w["origin"]
            for k, r in moves.get(t, {}).items():
                if key == "outside_pooled":
                    overlapping = any(
                        abs(ix(t) - ix(m)) < 6
                        for m in ["2018-02", "2018-03", "2021-05", "2021-06"]
                    )
                    if overlapping or r.get("annual", {}).get("suspect"):
                        continue
                f = w["cities"][k]["forecast_pct"]["A"]
                for a in r["actions"]:
                    v = f * labels[t, k]
                    by_arm[a][r.get("province", k), r["month"], f > 0] += int(
                        v < 0
                    ) - int(v > 0)
        for a, b in by_arm.items():
            w = sum(v > 0 for v in b.values())
            l = sum(v < 0 for v in b.values())
            assert z[key][a] == {"groups": len(b), "wins": w, "losses": l, "net": w - l}


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_lead():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    local = books(doc, "total")
    banks = province_books(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        p = z["province"]
        for q, regional, delay, home in [
            (z, None, 0, False),
            (z["delayed"], None, 7, False),
            (p, banks, 0, False),
            (p["delayed"], banks, 7, False),
            (p["household"], banks, 0, True),
        ]:
            moves = decisions(g, dates, prices, local, regional, delay, home)
            assert moves == q["rows"]
            verify_stats(q, g, labels, moves)
            verify_groups(q, g, labels, moves)
            if not delay and not home:
                verify_loss(q, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
