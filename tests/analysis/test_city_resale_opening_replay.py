"""Independent policy extraction, snapshot clocks, action timing and outcomes."""

import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
from math import prod
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_firstdip_replay import LAST as PARENT
from tests.analysis.test_city_resale_firstdip_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_firstdip_replay import derive
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-opening-20261216-v1.json"
SHA = "38cfd99a4b34098c3b9b4ce2deeabe78ec170909e6c203487b01d764d60f038f"
DATA = "docs/analysis/six-month/CITY_RESALE_OPENING_SOURCES_20261216.json"
REGION = [
    "AH",
    "安徽",
    "BJ",
    "北京",
    "CQ",
    "重庆",
    "FJ",
    "福建",
    "GD",
    "广东",
    "GS",
    "甘肃",
    "GX",
    "广西",
    "GZ",
    "贵州",
    "HA",
    "河南",
    "HB",
    "湖北",
    "HE",
    "河北",
    "HI",
    "海南",
    "HL",
    "黑龙江",
    "HN",
    "湖南",
    "JL",
    "吉林",
    "JS",
    "江苏",
    "JX",
    "江西",
    "LN",
    "辽宁",
    "NM",
    "内蒙古",
    "NX",
    "宁夏",
    "QH",
    "青海",
    "SC",
    "四川",
    "SD",
    "山东",
    "SN",
    "陕西",
    "SX",
    "山西",
    "TJ",
    "天津",
    "XJ",
    "新疆",
    "YN",
    "云南",
    "ZJ",
    "浙江",
]
CODES = dict(zip(REGION[::2], REGION[1::2], strict=True))


def book(doc):
    return load(str(ROOT.parents[1] / DATA), doc["sources"][DATA])


def days(t):
    issue = datetime.fromisoformat(t + "-08")
    start = (issue.replace(day=1) - timedelta(days=1)).replace(day=1) - timedelta(
        days=1
    )
    first = start.replace(day=1)
    return [
        (first + timedelta(days=i)).strftime("%Y%m%d")
        for i in range((issue - first).days)
    ]


@pytest.mark.skipif(
    "CROW_OX_CACHE" not in os.environ or not (ROOT / LAST).exists(),
    reason="requires policy snapshots",
)
def test_independent_sources():
    base = Path(os.environ["CROW_OX_CACHE"])
    series = book(load(LAST, SHA))
    assert len(series) == 13
    for t, r in series.items():
        raw = (base / (t + ".json")).read_bytes()
        assert sha256(raw).hexdigest() == r["metadata"]
        (meta,) = json.loads(raw)
        assert (
            meta["sha"] == r["commit"]
            and meta["commit"]["committer"]["date"] == r["date"]
        )
        assert t + "-10T16:00:00Z" <= r["date"] < t + "-11T16:00:00Z"
        assert r["retrieved"] > t + "-12"
        assert (
            r["url"]
            == "https://raw.githubusercontent.com/OxCGRT/covid-policy-tracker/"
            + r["commit"]
            + "/"
            + r["path"]
        )
        data = (base / (t + ".csv")).read_bytes()
        assert sha256(data).hexdigest() == r["sha256"]
        hdr = data[: data.index(b"\n")].decode().strip().split(",")
        assert [hdr[i] for i in (8, 14, 16)] == r["columns"]
        daily = defaultdict(dict)
        allowed = set(days(t))
        for line in data.splitlines():
            if not line.startswith(b"China,CHN,") or b",STATE_TOTAL," not in line[:100]:
                continue
            row = line.split(b",", 18)
            k = row[3].decode()[4:]
            day = row[5].decode()
            if k not in CODES or day not in allowed:
                continue
            assert day not in daily[k]
            daily[k][day] = "".join(
                str(int(float(row[j]))) if row[j] else "-" for j in (8, 14, 16)
            )
        assert {
            k: "".join(daily[k].get(d, "---") for d in sorted(allowed)) for k in CODES
        } == r["data"]


def indicators(t, r, lag):
    result = {}
    dates = days(t)
    for k, data in r["data"].items():
        old = [
            data[3 * i : 3 * i + 3]
            for i, d in enumerate(dates)
            if int(d[4:6]) == (ix(t) - lag) % 12 + 1
        ]
        week = [data[i : i + 3] for i in range(len(data) - 21, len(data), 3)]
        if any("-" in v for v in old + week):
            result[k] = None
        else:
            peak = [max(int(v[i]) for v in old) for i in range(3)]
            recent = [sorted(int(v[i]) for v in week)[3] for i in range(3)]
            diffs = [a - b for a, b in zip(peak, recent, strict=True)]
            result[k] = {
                "peak": peak,
                "week": recent,
                "pressure": peak[0] > 1 or peak[1] > 0 or peak[2] > 1,
                "ease": min(diffs) >= 0 and max(diffs) > 0,
            }
    return result


def signals(old, policy, mapping):
    output = {}
    for t, batch in old.items():
        if t not in policy:
            continue
        for k, r in batch.items():
            condition = policy[t][mapping[k]]
            h = bool(condition and condition["pressure"])
            e = bool(condition and condition["ease"])
            flags = "C" if h and e else ""
            if "P" in r["actions"]:
                flags = "PBCD" if flags else "BD" if h else "D"
            output.setdefault(t, {})[k] = {
                "actions": flags,
                "complete": condition is not None,
                "h": h,
                "e": e,
            }
    return output


def compare(q, keys, rows, mapping, labels, prices, calls):
    samples = [
        (t, k, r) for t, batch in rows.items() for k, r in batch.items() if k in keys
    ]
    assert q["support"] == {
        "n": len(samples),
        "complete": sum(r["complete"] for _, _, r in samples),
        "pressure": sum(r["h"] for _, _, r in samples),
        "ease": sum(r["e"] for _, _, r in samples),
    }
    for arm, result in q["parts"]["all"].items():
        groups = defaultdict(list)
        counts = Counter(n=0, saved=0, lost=0, net=0, adverse=0)
        delta = 0
        for t, k, r in samples:
            if arm not in r["actions"]:
                continue
            y = labels[t, k]
            h = sign(y)
            a = calls[t, k]
            worst = (
                prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                - 2000**6
            )
            counts.update(
                n=1, saved=int(h > 0), lost=int(h < 0), net=h, adverse=sign(worst)
            )
            delta += abs(y + a / 2) - abs(y - a)
            groups[t, mapping[k]].append(h)
        counts["delta"] = delta
        assert result == pytest.approx(dict(counts), abs=1e-10)
        values = {i: Fraction(sum(seq), len(seq)) for i, seq in groups.items()}
        assert q["pooled"][arm] == {
            "n": len(values),
            "net": str(sum(values.values())),
            "no_beijing": str(sum(v for (_, k), v in values.items() if k != "BJ")),
        }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_opening():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    areas = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    mapping = {city: k for k, v in CODES.items() for city in areas[v]}
    for s, lag in (("initial", 2), ("revision", 1)):
        z = doc["publication_proxy"][s]
        g = base[s]
        calls = {
            (w["origin"], k): c["forecast_pct"]["A"]
            for w in g["windows"]
            for k, c in w["cities"].items()
        }
        labels, orig, peers = derive(g, dates, prices, lag)
        policy = {t + "-12": indicators(t, r, lag) for t, r in book(doc).items()}
        assert policy == z["policy"]
        rows = signals(orig, policy, mapping)
        control = signals(peers, policy, mapping)
        assert rows == z["rows"] and control == z["control"]
        verify_stats(z, g, labels, rows)
        donors = set(g["groups"]["donors"]) - {"兰州"}
        for name, q in z["opening"].items():
            ref = name == "peers"
            keys = donors if ref else set(g["groups"][name]) - donors
            compare(q, keys, control if ref else rows, mapping, labels, prices, calls)
