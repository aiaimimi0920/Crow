"""Check seven notices and score calendars from an independent day list."""

import json
import os
from datetime import datetime
from fractions import Fraction
from hashlib import sha256
from math import prod
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_bjratio_replay import LAST as PARENT
from tests.analysis.test_city_resale_bjratio_replay import (
    ROOT,
    context,
    durations,
    ix,
    load,
    middle,
    outcomes,
    sign,
    to_list,
    verify_stats,
)
from tests.analysis.test_city_resale_bjratio_replay import SHA as PARENT_SHA

LAST = "city-resale-bjshift-20261216-v1.json"
SHA = "94191bba8dd4934fd4d2d443f3c67d2a22b89537bd97259b444c348559d9c42d"
TABLE = "docs/analysis/six-month/CITY_RESALE_BJSHIFT_SOURCES_20261216.json"

# Independent transcription restricted to months with a usable total and half.
CHANGES = {
    "2012-04": ([2, 3, 4, 29, 30], [1, 28]),
    "2012-06": ([22, 23, 24], []),
    "2012-09": ([30], [29]),
    "2013-01": ([1, 2, 3], [5, 6]),
    "2013-06": ([10, 11, 12], [8, 9]),
    "2014-10": ([1, 2, 3, 4, 5, 6, 7], [11]),
    "2016-04": ([4], []),
    "2016-09": ([15, 16, 17], [18]),
    "2017-01": ([1, 2, 27, 28, 29, 30, 31], [22]),
    "2017-05": ([1, 28, 29, 30], [27]),
}


@pytest.mark.skipif(
    "CROW_BJHALF_CACHE" not in os.environ or not (ROOT / LAST).exists(),
    reason="requires sealed receipt and original notices",
)
def test_seven_sources():
    from lxml.html import fromstring

    cache = Path(os.environ["CROW_BJHALF_CACHE"])
    doc = load(LAST, SHA)
    source = (ROOT.parents[1] / TABLE).read_bytes()
    assert sha256(source).hexdigest() == doc["sources"][TABLE]
    rows = json.loads(source)
    assert len(rows) == 7
    for key, r in rows.items():
        raw = (cache / r["url"].split("/")[-1]).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        enc = "utf8" if b"utf-8" in raw[:500].lower() else "gb18030"
        tree = fromstring(raw.decode(enc, errors="replace"))
        (stamp,) = tree.xpath(
            '//*[@class="left_time" or @class="left-time" or @class="content_left_time"]'
        )
        dt = datetime.fromisoformat(r["published"])
        assert dt.strftime("%Y年%m月%d日") in stamp.text_content()
        assert dt.strftime("/%Y/%m-%d/") in r["url"]
        (block,) = tree.xpath('//*[contains(@class,"left_zw")]')
        text = "".join(block.text_content().split())
        assert r["calendar"] in text
        if key == "apec":
            assert "房屋登记部门" in text
        else:
            assert key + "年" in text and "国务院" in text


def lengths(t):
    front, back, _ = durations(ix(t) - 1)
    month = str(front[0])[:7]
    off, work = CHANGES.get(month, ([], []))
    result = []
    for days in (front, back):
        all_days = {d.day for d in days}
        wd = {d.day for d in days if d.weekday() < 5}
        n = wd.difference(off) | all_days.intersection(work)
        l = n
        if month == "2014-11":
            l = n.difference(range(7, 13)) | all_days.intersection([2, 15])
        result.append(tuple(map(len, (all_days, wd, n, l))))
    return [list(pair) for pair in zip(*result, strict=True)]


def plans(snaps):
    prior = []
    out = {}
    for t, v in sorted(snaps.items()):
        if not v["full"]:
            continue
        days = lengths(t)
        e = v["early"]
        cur = [
            [Fraction(n - e, b) / Fraction(e, a) for n in v["full"]] for a, b in days
        ]
        if len(prior) >= 3:
            center = []
            votes = []
            for col, q in enumerate(cur):
                low, high = [middle([x[col][j] for x in prior]) for j in (0, 1)]
                center.append([low, high])
                votes.append(int(min(q) > max(high, 1)) - int(max(q) < min(low, 1)))
            x, y, b, c = votes
            d = x if x == y else 0
            out[t] = {
                "signals": [b if b == c == d else 0, b, c, d],
                "explicit": v["explicit"],
                "days": days,
                "ratios": to_list(cur),
                "center": to_list(center),
            }
        prior.append(cur)
    return out


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_shift():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    snaps, dates, prices, panel = context(doc)
    prepared = plans(snaps)
    months = set()
    for t in ("2014-11", "2014-12"):
        ticks = []
        for i in range(1, 7):
            m = ix(t) + i
            months.add(m)
            ticks.append(prices[m]["北京"])
        q = doc["cases"]["paths"][t]
        assert q["ticks"] == ticks
        shifted = [2 * v - 1 for v in ticks]
        assert q["drop_one"] == all(prod(shifted) // v > 2000**5 for v in shifted)
    assert sorted(months) == [ix(v) for v in doc["cases"]["months"]]
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        rows = {}
        for w in g["windows"]:
            t = w["origin"]
            if t not in prepared:
                continue
            h = w["cities"]["北京"]["forecast_sign"]["A"]
            r = prepared[t]
            act = "".join(
                a for a, s in zip("PBCD", r["signals"], strict=True) if s * h == -1
            )
            rows[t] = {"北京": dict(r, actions=act)}
        assert rows == z["rows"]
        verify_stats(z, g, labels, rows)
        for key, ref in z["stress"].items():
            gains = []
            for w in g["windows"]:
                t = w["origin"]
                if t not in rows or "P" not in rows[t]["北京"]["actions"]:
                    continue
                if key == "outside" and months.intersection(
                    range(ix(t) + 1, ix(t) + 7)
                ):
                    continue
                if key == "dated" and not prepared[t]["explicit"]:
                    continue
                h = w["cities"]["北京"]["forecast_sign"]["A"]
                ticks = [prices[ix(t) + d]["北京"] for d in range(1, 7)]
                gains.append(
                    (
                        -h * sign(labels[t, "北京"]),
                        -h * sign(prod(2 * v + h for v in ticks) - 2000**6),
                    )
                )
            assert (ref["n"], ref["net"], ref["adverse"]) == (
                len(gains),
                sum(q[0] for q in gains),
                sum(q[1] for q in gains),
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
