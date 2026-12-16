"""Independent article extraction, date slicing, rational rates and paired scoring."""

import csv
import os
import re
from calendar import Calendar
from datetime import datetime
from fractions import Fraction
from hashlib import sha256
from math import prod
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_mtdguard_replay import LAST as PARENT
from tests.analysis.test_city_resale_mtdguard_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bjhalf-20261216-v1.json"
SHA = "59c3eac10e998faffbeff2a96a1c10689b0031c3ea6a3397303fbef41937570e"
TABLE = "docs/analysis/six-month/CITY_RESALE_BJHALF_SOURCES_20261216.csv"


def articles(doc):
    data = (ROOT.parents[1] / TABLE).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][TABLE]
    return list(csv.DictReader(data.decode().splitlines()))


@pytest.mark.skipif(
    "CROW_BJHALF_CACHE" not in os.environ or not (ROOT / LAST).exists(),
    reason="requires sealed receipt and original articles",
)
def test_independent_lxml():
    from lxml.html import fromstring

    cache = Path(os.environ["CROW_BJHALF_CACHE"])
    rows = articles(load(LAST, SHA))
    assert len(rows) == 41
    for r in rows:
        day = datetime.fromisoformat(r["published"])
        assert day.strftime("/%Y/%m-%d/") in r["url"]
        raw = (cache / r["url"].split("/")[-1]).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        enc = "utf8" if b"utf-8" in raw[:500].lower() else "gb18030"
        tree = fromstring(raw.decode(enc, errors="replace"))
        (stamp,) = tree.xpath(
            '//*[@class="left_time" or @class="left-time" or @class="content_left_time"]'
        )
        assert stamp.text_content().strip().startswith(day.strftime("%Y年%m月%d日"))
        (block,) = tree.xpath('//*[contains(@class,"left_zw")]')
        text = "".join(block.text_content().split())
        assert "北京" in text and chr(65533) not in text
        hits = re.findall(
            r"二手住宅(?:共完成|共|的|已)?网签(?:总量|量)?(?:仅为|为)?([0-9]+)套", text
        )
        assert hits.count(r["units"]) == 1
        segment = text[: text.index(r["anchor"])][-300:]
        assert r["period"] in segment
        assert r["period"].startswith(str(int(r["month"][5:])) + "月")
        assert ("上半月" in r["period"]) == (r["role"] == "half")


def durations(m):
    dates = [
        d
        for d in Calendar().itermonthdates(m // 12, 1 + m % 12)
        if d.month == 1 + m % 12
    ]
    return [dates[:15], dates[15:], dates]


def contrast(a, ds, b, es):
    result = []
    for days in (7, 5):
        d = sum(t.weekday() < days for t in ds)
        e = sum(t.weekday() < days for t in es)
        signs = {sign(Fraction(x, d) - Fraction(y, e)) for x in a for y in b}
        result.append(signs.pop() if len(signs) == 1 else 0)
    return result


def reconstruct(rows, old):
    snapshots = {}
    for w in old:
        t = w["origin"]
        assert w["issued_on"] == t
        m = ix(t) - 1
        ready = [r for r in rows if r["published"] < t]
        half = [r for r in ready if ix(r["month"]) == m and r["role"] == "half"]
        if not half:
            continue
        (row,) = half
        e = int(row["units"])
        totals = []
        filled = []
        for j, q in enumerate(w["cities"]["北京"]["volume"]["volumes"][:2]):
            recent = [
                r for r in ready if ix(r["month"]) == m - j and r["role"] != "half"
            ]
            values = []
            if q:
                assert q["last"] < t and ix(q["month"]) == m - j
                values.extend((q["low"], q["high"]))
            if any(r["role"] != "full" for r in recent):
                totals.append(None)
                filled.append(False)
            else:
                values.extend(int(r["units"]) for r in recent)
                totals.append([min(values), max(values)] if values else None)
                filled.append(bool(recent))
        f, g = totals
        v = snapshots[t] = {
            "full": f,
            "early": e,
            "previous_total": g,
            "added": filled,
            "explicit": "15日" in row["period"],
        }
        if f:
            a, b, c = durations(m)
            late = v["late"] = [n - e for n in f]
            v["B"] = contrast(late, b, [e], a)
            if g:
                back = durations(m - 1)[2]
                v["C"] = contrast(late, b, g, back)
                v["D"] = contrast(f, c, g, back)
    return snapshots


def context(doc):
    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read("city-resale-demandline-20261215-v1.json")["publication_proxy"][
        "initial"
    ]["windows"]
    return reconstruct(articles(doc), prior), dates, prices, panel


def outcomes(stage, g, prices, dates):
    labels = {}
    for w in g["windows"]:
        t = w["origin"]
        assert w["issued_on"] == (t if stage == "initial" else dates[ix(t) - 1])
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[ix(t) + d][k] for d in range(1, 7)) - 10**18
            ) / 10**16
    return labels


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bjhalf():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    snaps, dates, prices, panel = context(doc)
    assert snaps == doc["snapshots"]
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        moves = {}
        for w in g["windows"]:
            t = w["origin"]
            v = snaps.get(t)
            if not v or not v["full"]:
                continue
            h = sign(w["cities"]["北京"]["forecast_pct"]["A"])
            act = "".join(a for a in "BCD" if h and v.get(a) == [-h, -h])
            if "BC" in act:
                act = "P" + act
            moves[t] = {"北京": dict(v, actions=act)}
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        for key, part in z["half"]["parts"].items():
            for arm, ref in part.items():
                scores = []
                for w in g["windows"]:
                    t = w["origin"]
                    if t not in moves:
                        continue
                    r = moves[t]["北京"]
                    flags = {
                        "dated": r["explicit"],
                        "common": r["previous_total"],
                        "early": t[:4] < "2015",
                        "late": t[:4] >= "2015",
                        "original": r["added"] == [False, False],
                    }
                    if not flags[key] or arm not in r["actions"]:
                        continue
                    h = sign(w["cities"]["北京"]["forecast_pct"]["A"])
                    adverse = -h * sign(
                        prod(2 * prices[ix(t) + j]["北京"] + h for j in range(1, 7))
                        - 2000**6
                    )
                    scores.append((-h * sign(labels[t, "北京"]), adverse))
                assert (ref["n"], ref["net"], ref["adverse"]) == (
                    len(scores),
                    sum(q[0] for q in scores),
                    sum(q[1] for q in scores),
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
