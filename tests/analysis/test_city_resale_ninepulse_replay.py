"""Independent visible-text, release-date, direction and timing checks."""

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from itertools import product
from math import prod
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from src.analysis.six_month.contracts import HOLDOUT_CITIES
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats
from tests.analysis.test_city_resale_quotatail_replay import LAST as PARENT
from tests.analysis.test_city_resale_quotatail_replay import SHA as PARENT_SHA

LAST = "city-resale-ninepulse-20261216-v1.json"
SHA = "d112edc62e2e8d9b38608a00b38d87d2415f7018f4cdc6fc53b3dcc46cb5ee90"
INDEX = "docs/analysis/six-month/CITY_RESALE_NINEPULSE_SOURCES_20261216.json"


def snapshots(cache, data):
    def checked(key, item):
        raw = (cache / key).read_bytes()
        assert sha256(raw).hexdigest() == item["sha256"]
        return raw

    expected = {}
    for year, cat in zip([2020, 2021], data["catalogs"], strict=True):
        rows = json.loads(checked(str(year) + ".cat", cat))["data"]
        assert len(rows) == cat["hits"]
        for r in rows:
            title = r["title"]
            if (
                "周报" in title
                and "房地产" in title
                and not any(k in title for k in HOLDOUT_CITIES)
            ):
                expected[r["infoCode"]] = r["publishDate"][:10]
    for r in data["reports"]:
        code = r["id"]
        assert expected.pop(code) == r["day"]
        html = checked(code + ".html", r).decode()
        assert str(r["link_ms"]) + ".pdf" in html and r["entered"] in html
        body = "".join(
            "".join(p.get_text().split())
            for p in BeautifulSoup(html, "html.parser").find_all("p")
        )
        if "全国9城成交面积为" not in body:
            assert r["skip"] in ("scope", "missing")
            continue
        periods = set(re.findall(r"(\d{4})年第(\d+)周", body))
        if len(periods) != 1:
            assert r["skip"] == "ambiguous_week"
            continue
        if "同期受春节影响基数为0" in body:
            assert r["skip"] == "zero_base"
            continue
        assert tuple(map(int, periods.pop())) == (r["year"], r["week"])
        a, b, c = body.split("全国9城成交面积为")[1].split("，")[:3]
        assert int(a.removesuffix("万平米")) == r["area"]
        assert (0 if b == "同比持平" else Decimal(b[4:-1]) * 10) == r["yoy"]
        assert Decimal(re.split("[%；。]", c[2:])[0]) * 10 == r["previous"]
    assert not expected


def weekly(data):
    valid = {}
    for r in data["reports"]:
        link = datetime.fromtimestamp(r["link_ms"] / 1000, timezone(timedelta(hours=8)))
        assert r["by"] == max(
            r["entered"][:10],
            str(link.date()),
            r["day"],
            str(date.fromisoformat(r["id"][2:10])),
        )
        if "skip" not in r:
            key = r["year"], r["week"]
            assert key not in valid
            valid[key] = r
    assert len(valid) == 39
    return valid


def earlier(q, valid):
    p = valid.get((q["year"], q["week"] - 1))
    if (
        p
        and 4
        <= (date.fromisoformat(q["day"]) - date.fromisoformat(p["day"])).days
        <= 10
    ):
        return p
    return None


def reconstruct(g, s, valid, dates, prices):
    moves, labels, waves = {}, {}, {}
    for w in g["windows"]:
        t, issued = w["origin"], w["issued_on"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, v in dates.items() if v <= issued)
        )
        assert issued == (t if s == "initial" else dates[m])
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
        q = max(
            (v for v in valid.values() if v["by"] < issued),
            key=lambda r: r["day"],
            default=None,
        )
        if (
            not q
            or (date.fromisoformat(issued) - date.fromisoformat(q["day"])).days > 14
        ):
            continue
        chain = [q]
        while len(chain) < 4:
            p = earlier(chain[-1], valid)
            if not p or p["by"] >= issued:
                break
            chain.append(p)
        calls = ""
        if (
            len(chain) == 4
            and max([r["yoy"] for r in chain] + [r["previous"] for r in chain[:3]]) < 0
        ):
            calls += "P"
        if len(chain) >= 2 and max(q["yoy"], chain[1]["yoy"], q["previous"]) < 0:
            calls += "B"
        if q["yoy"] < 0:
            calls += "C"
        if len(chain) == 4:
            calls += "D"
        info = waves[t] = {"ids": [r["id"] for r in reversed(chain)], "actions": calls}
        for k, c in w["cities"].items():
            if sign(c["forecast_pct"]["A"]) == 1:
                recent = prod(prices[m - j][k] for j in (0, 1, 2))
                old = prod(prices[m - j][k] for j in (3, 4, 5))
                if recent < old:
                    moves.setdefault(t, {})[k] = info
    return moves, labels, waves


def monthly(z, waves, labels, moves):
    for name, r in z["signal"].items():
        full = []
        actual = []
        for t, info in waves.items():
            y = [sign(labels[t, k]) for k in z["groups"][name] if k in moves.get(t, {})]
            assert r["months"][t] == {
                "n": len(y),
                "recover": y.count(-1),
                "net": -sum(y),
            }
            if len(info["ids"]) == 4:
                full.append(-sum(y))
            if "P" in info["actions"]:
                actual.append(-sum(y))
        values = [
            sum(x * y for x, y in zip(mask, full, strict=True))
            for mask in product((0, 1), repeat=len(full))
            if sum(mask) == len(actual)
        ]
        assert r["timing"] == {
            "n": len(actual),
            "net": sum(actual),
            "drop": sum(actual) - max(actual, default=0),
            "total": len(values),
            "at_least": sum(x >= sum(actual) for x in values),
        }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_ninepulse_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    raw = (ROOT.parents[1] / INDEX).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][INDEX]
    data = json.loads(raw)
    valid = weekly(data)
    pairs = [(p, q) for q in valid.values() if (p := earlier(q, valid))]
    assert doc["revisions"] == {
        "n": len(pairs),
        "different": sum(p["yoy"] != q["previous"] for p, q in pairs),
        "changed_decline": [
            [p["id"], q["id"]]
            for p, q in pairs
            if (p["yoy"] < 0) != (q["previous"] < 0)
        ],
    }

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read("city-resale-quotaprint-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        moves, labels, waves = reconstruct(g, s, valid, dates, prices)
        assert moves == z["rows"] and waves == z["waves"]
        assert z["policy"] == {
            t: {
                "wave": waves.get(t),
                "eligible": sorted(set(rs) & set(moves.get(t, {}))),
            }
            for t, rs in prior[s]["rows"].items()
        }
        verify_stats(z, g, labels, moves)
        monthly(z, waves, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


if __name__ == "__main__":
    import sys

    data = json.loads((ROOT.parents[1] / INDEX).read_bytes())
    snapshots(Path(sys.argv[1]), data)
    print(
        "verified source pages", Counter(r.get("skip", "ok") for r in data["reports"])
    )
