"""Independent continuation, scope and month-level policy accounting."""

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from math import fsum, prod
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from src.analysis.six_month.contracts import HOLDOUT_CITIES
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_ninepulse_replay import INDEX as EARLY
from tests.analysis.test_city_resale_ninepulse_replay import LAST as PARENT
from tests.analysis.test_city_resale_ninepulse_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-nineturn-20261216-v1.json"
SHA = "4757c1cf6103fbb813bdaa05f703d8b234864813013498ac5f3820af7b718b19"
INDEX = "docs/analysis/six-month/CITY_RESALE_NINETURN_SOURCES_20261216.json"


def snapshots(cache, data):
    expected = {}
    for cat in data["catalogs"]:
        day = cat["url"].split("beginTime=")[1][:10]
        raw = (cache / (day + ".cat")).read_bytes()
        assert sha256(raw).hexdigest() == cat["sha256"]
        rows = json.loads(raw)["data"]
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
        raw = (cache / (code + ".html")).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        html = raw.decode()
        assert str(r["link_ms"]) + ".pdf" in html and r["entered"] in html
        body = "".join(
            "".join(p.get_text().split())
            for p in BeautifulSoup(html, "html.parser").find_all("p")
        )
        found = []
        for segment in body.split("全国")[1:]:
            first = segment.split("；")[0].split("。")[0]
            m = re.match(
                r"(\d+)城二手房成交面积为(\d+)万平米，([^，]+)，前值([+-]?\d+)%", first
            )
            if m:
                found.append(m.groups())
        if not found:
            assert r["skip"] == "no_pair"
            continue
        ((size, area, growth, before),) = found
        assert int(size) == r["cities"] and int(area) == r["area"]
        assert (0 if growth == "同比持平" else int(growth[4:-1]) * 10) == r["yoy"]
        assert int(before) * 10 == r["previous"]
        assert set(re.findall(r"(\d{4})年第(\d+)周", body)) == {
            (str(r["year"]), str(r["week"]))
        }
    assert not expected


def weekly(doc):
    records = {}
    for path in (EARLY, INDEX):
        raw = (ROOT.parents[1] / path).read_bytes()
        assert doc["sources"][path] == sha256(raw).hexdigest()
        for r in json.loads(raw)["reports"]:
            if "skip" in r:
                continue
            link = datetime.fromtimestamp(
                r["link_ms"] / 1000, timezone(timedelta(hours=8))
            )
            assert r["by"] == max(
                r["entered"][:10],
                str(link.date()),
                r["day"],
                str(date.fromisoformat(r["id"][2:10])),
            )
            key = r["year"], r["week"]
            assert key not in records
            records[key] = dict(r, cities=r.get("cities", 9))
    assert len(records) == 199
    return records


def sequence(valid, issued):
    v = max(
        (r for r in valid.values() if r["by"] < issued),
        key=lambda r: r["day"],
        default=None,
    )
    if not v or (date.fromisoformat(issued) - date.fromisoformat(v["day"])).days > 14:
        return None
    chain = [v]
    for j in (1, 2, 3):
        q = valid.get((v["year"], v["week"] - j))
        if not q or q["by"] >= issued or q["cities"] != v["cities"]:
            break
        if (
            not 4
            <= (date.fromisoformat(chain[0]["day"]) - date.fromisoformat(q["day"])).days
            <= 10
        ):
            break
        chain.insert(0, q)
    total = sum(sign(r["yoy"]) for r in chain) + sum(
        sign(r["previous"]) for r in chain[1:]
    )
    return {
        "sign": sign(total) if abs(total) == 7 else 0,
        "ids": [r["id"] for r in chain],
        "cities": v["cities"],
    }


def independent(g, s, valid, dates, prices):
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
        v = sequence(valid, issued)
        if not v:
            continue
        waves[t] = v
        if len(v["ids"]) < 4:
            continue
        assert all(dates[j] <= issued for j in range(m - 5, m + 1))
        recent = {
            k: prod(prices[j][k] for j in range(m - 2, m + 1)) for k in w["cities"]
        }
        b = v["breadth"] = []
        for name in ("joint", "market16"):
            group = g["groups"][name]
            count = Counter(sign(recent[k] - 10**9) for k in group)
            b.append(next((h for h in (1, -1) if count[h] * 2 > len(group)), 0))
        for k, c in w["cities"].items():
            h = sign(c["forecast_pct"]["A"])
            if h * v["sign"] != -1:
                continue
            flags = ""
            if h == 1:
                flags = "P" if min(b) == 1 else ""
                if recent[k] < prod(prices[j][k] for j in range(m - 5, m - 2)):
                    flags += "B"
                flags += "C"
            elif max(b) == -1:
                flags = "D"
            if flags:
                moves.setdefault(t, {})[k] = dict(v, actions=flags)
    return moves, labels, waves


def monthly(z, g, waves, labels, moves):
    for name, r in z["signal"].items():
        for phase in ("early", "late"):
            result = r[phase]
            months = {}
            for w in g["windows"]:
                t = w["origin"]
                if "breadth" not in waves.get(t, {}) or (t[:4] >= "2022") != (
                    phase == "late"
                ):
                    continue
                calls = {
                    k: w["cities"][k]["forecast_pct"]["A"] for k in g["groups"][name]
                }
                bull = [k for k, x in calls.items() if sign(x) > 0]
                made = [
                    k
                    for k in bull
                    if "P" in moves.get(t, {}).get(k, {}).get("actions", "")
                ]
                y = [sign(labels[t, k]) for k in bull]
                months[t] = {
                    "n": len(made),
                    "net": -sum(sign(labels[t, k]) for k in made),
                    "bull": len(y),
                    "recover": y.count(-1),
                    "delta": fsum(
                        abs(labels[t, k] + calls[k] / 2) - abs(labels[t, k] - calls[k])
                        for k in made
                    ),
                }
                assert result["months"][t] == pytest.approx(months[t], abs=1e-10)
            assert result["months"].keys() == months.keys()
            nets = [a["net"] for a in months.values() if a["n"]]
            assert result["drop"] == sum(nets) - max(nets, default=0)
            for k in ("net", "n", "delta"):
                assert abs(result[k] - fsum(a[k] for a in months.values())) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_nineturn_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    valid = weekly(doc)

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        moves, labels, waves = independent(g, s, valid, dates, prices)
        assert moves == z["rows"] and waves == z["waves"]
        verify_stats(z, g, labels, moves)
        monthly(z, g, waves, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


if __name__ == "__main__":
    import sys

    data = json.loads((ROOT.parents[1] / INDEX).read_bytes())
    snapshots(Path(sys.argv[1]), data)
    print(
        "verified source pages",
        Counter(r.get("cities", "excluded") for r in data["reports"]),
    )
