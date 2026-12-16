"""Independent visible paragraph, dated action and split-horizon accounting."""

import json
import re
from collections import Counter, defaultdict
from hashlib import sha256
from math import fsum, prod
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_ninebreadth_replay import LAST as PARENT
from tests.analysis.test_city_resale_ninebreadth_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_nineturn_replay import independent, weekly
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-ninejoint-20261216-v1.json"
SHA = "2f9ad4c957b01c9d949f842769969e25237b57b15826d7af658efc9b9f0a8785"
INDEX = "docs/analysis/six-month/CITY_RESALE_NINEJOINT_SOURCES_20261216.json"


def sources(doc, valid):
    raw = (ROOT.parents[1] / INDEX).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][INDEX]
    data = json.loads(raw)
    assert data.keys() == {r["id"] for r in valid.values()}
    return data


def snapshots(caches, data, valid):
    for (year, week), r in valid.items():
        key = r["id"]
        raw = (caches[int(year >= 2022)] / (key + ".html")).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        body = "".join(
            "".join(p.get_text().split())
            for p in BeautifulSoup(raw.decode(), "html.parser").find_all("p")
        )
        prefix = f"{year}年第{week}周，全国"
        found = []
        for piece in body.split(prefix)[1:]:
            scope, sep, rest = piece.partition("成交面积")
            if not sep or scope not in (
                "32城",
                "30大中城市",
                "64城商品住宅",
                "68城商品住宅",
            ):
                continue
            if scope == "32城":
                assert re.search("新房：(?:根据房管局数据，)?" + prefix + scope, body)
            if (
                scope == "30大中城市"
                and "全国30大中城市新房成交面积" not in piece.split("二手房")[0]
            ):
                assert data[key] == {"skip": "unconfirmed"}
                found.append(data[key])
                continue
            area, rate = rest.split("，")[:2]
            assert area.endswith("万平米")
            if rate == "同比持平":
                value = 0
            else:
                assert rate[:4] in ("同比增加", "同比下降", "同比增长")
                assert rate.endswith("%")
                value = int(rate[4:-1]) * (-1 if "下降" in rate else 1)
            found.append({"area": int(area[:-3]), "scope": scope, "yoy_pct": value})
        assert found == [data[key]], key


def rebuild(g, stage, valid, dates, prices, data):
    candidates, labels, _ = independent(g, stage, valid, dates, prices)
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        for k, r in candidates.get(t, {}).items():
            if not set("PD").intersection(r["actions"]):
                continue
            v = r["sign"]
            reports = [data[i] for i in r["ids"]]
            assert len(reports) == 4
            scopes = {x.get("scope") for x in reports}
            state = "missing"
            if None not in scopes and len(scopes) == 1:
                votes = sum(sign(x["yoy_pct"]) for x in reports)
                state = "yes" if votes == v * 4 else "no"
            local = sign(prices[ix(w["reference_month"])][k] - 1000) == v
            choices = ("BD", "PBCD") if state == "yes" else ("D", "CD")
            moves.setdefault(t, {})[k] = {
                "actions": choices[local],
                "local": local,
                "ids": r["ids"],
                "move": v,
                "new_home": state,
            }
    return moves, labels


def verify_groups(z, g, moves, labels, prices):
    forecasts = {
        (w["origin"], k): c["forecast_pct"]["A"]
        for w in g["windows"]
        for k, c in w["cities"].items()
    }
    for group, result in z["signal"].items():
        for side, v in (("rise", 1), ("fall", -1)):
            bins = defaultdict(list)
            for t, cells in moves.items():
                for k, r in cells.items():
                    if k not in g["groups"][group] or v != r["move"]:
                        continue
                    key = r["new_home"] + ("_local" if r["local"] else "_other")
                    a, b = [
                        v * (prod(prices[j + ix(t)][k] for j in js) - 10**9) > 0
                        for js in (range(1, 4), range(4, 7))
                    ]
                    f, y = forecasts[t, k], labels[t, k]
                    error = abs(y + 0.5 * f) - abs(y - f)
                    bins[key].append((t, v * sign(y), a, b, error))
            assert bins.keys() == result[side].keys()
            for key, rows in bins.items():
                q = result[side][key]
                months = Counter()
                for t, n, *_ in rows:
                    months[t] += n
                assert dict(months) == q["months"] and len(rows) == q["n"]
                assert sum(n for _, n, *_ in rows) == q["net"]
                assert (
                    min(sum(n for t, n, *_ in rows if t != omit) for omit in months)
                    == q["drop"]
                )
                assert sum(a for _, _, a, _, _ in rows) == q["early"]
                assert sum(b for _, _, _, b, _ in rows) == q["late"]
                assert sum(a and not b for _, _, a, b, _ in rows) == q["faded"]
                assert abs(fsum(r[-1] for r in rows) - q["delta"]) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_joint_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    valid = weekly(doc)
    data = sources(doc, valid)

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    for stage, g in read("city-resale-dissentrank-20261216-v1.json")[
        "publication_proxy"
    ].items():
        assert all(w["issued_on"] < doc["earliest_report"][:10] for w in g["windows"])
        z = doc["publication_proxy"][stage]
        moves, labels = rebuild(g, stage, valid, dates, prices, data)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        verify_groups(z, g, moves, labels, prices)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


if __name__ == "__main__":
    import sys

    receipt = load(LAST, SHA)
    reports = weekly(receipt)
    snapshots(list(map(Path, sys.argv[1:])), sources(receipt, reports), reports)
    print("verified weekly pairs", len(reports))
