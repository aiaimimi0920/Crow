"""Recover the signs from monthly postings, not from saved decision flags."""

import os
import re
from datetime import date
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from math import ceil, floor, fsum, prod
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_landentry_replay import check_stats, sheet
from tests.analysis.test_city_resale_landrelative_replay import LAST as PARENT
from tests.analysis.test_city_resale_landrelative_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-whmix-20261216-v1.json"
SHA = "8ceeb9bd9be39f52b401b1eb92c24b9ef7001f2c5cd1f216727c895e80f0b03e"
SHEET = "docs/analysis/six-month/CITY_RESALE_WHMIX_SOURCES_20261216.json"
GZ = "docs/analysis/six-month/CITY_RESALE_GZSHARE_SOURCES_20261216.json"


def radius(s):
    return Q(1, 2 * 10 ** len(s.partition(".")[2]))


def possible(r, n):
    ranges = []
    for s in r["shares"]:
        lo = (Q(s) - radius(s)) * n / 100
        hi = (Q(s) + radius(s)) * n / 100
        ranges.append(range(ceil(lo), floor(hi) + 1))
    return any(sum(v) == n for v in product(*ranges))


def verify_book(doc):
    records = sheet(doc, SHEET)["reports"]
    assert len(records) == 66
    district = "city-wuhan-district-source-20261213-v1.json"
    totals = {
        r["month"]: sum(x[0] for x in r["values"].values())
        for r in load(district, doc["inputs"][district])["sources"]
        if r["usable"]
    }
    diff = {}
    for m, r in records.items():
        assert abs(sum(map(Q, r["shares"])) - 100) <= sum(map(radius, r["shares"]))
        assert r["sum_ok"]
        assert r["by"] == max(
            r["published"][:10],
            date.fromisoformat(r["url"].split("/t")[-1][:8]).isoformat(),
        )
        if r["units"]:
            n = r["units"]
            assert possible(r, n) == r["units_ok"]
            diff[m] = n - totals[m]
    assert (
        doc["district_difference"] == diff
        and len(diff) == 18
        and not any(diff.values())
    )
    return records


def states(windows, wh, gz, delay):
    used = set()
    by_i = {ix(m): m for m in wh}
    gz_i = {ix(m): r for m, r in gz.items()}
    for w in windows:
        t = w["origin"]
        now = ix(t)
        day = date.fromisoformat(w["issued_on"]).toordinal() - delay
        i = max(
            (
                j
                for j, m in by_i.items()
                if date.fromisoformat(wh[m]["by"]).toordinal() < day
            ),
            default=0,
        )
        if i >= now - 2 and i - 1 in by_i and i not in used:
            a, b = [wh[by_i[j]] for j in (i - 1, i)]
            if date.fromisoformat(a["by"]).toordinal() < day and (
                a["scope"],
                a["edge"],
            ) == (b["scope"], b["edge"]):
                used.add(i)
                exact = bool(a["units"] and b["units"])
                marks = ""
                for x, y in zip(a["shares"], b["shares"], strict=True):
                    gap = Q(y) - Q(x)
                    marks += (
                        "0"
                        if abs(gap) <= radius(x) + radius(y)
                        else "+"
                        if gap > 0
                        else "-"
                    )
                yield (
                    t,
                    "武汉",
                    marks,
                    exact and b["units"] > a["units"],
                    bool(a["units_ok"] and b["units_ok"]),
                )
        r = gz_i.get(now - 1)
        if r and r["explicit"] and date.fromisoformat(r["published"]).toordinal() < day:
            yield t, "广州", r["shares"], bool(r["bp"]) and r["bp"][0] > 0, False


def verify(stage, g, forecast, labels, prices, wh, gz, z, delay):
    actual = {
        (t, c)
        for t, v in z["states"].items()
        for c, r in v.items()
        if r["source"] == "used"
    }
    events = {}
    for t, k, marks, up, ok in states(g["windows"], wh, gz, delay):
        actual.remove((t, k))
        r = z["states"][t][k]
        assert (r["shares"], r["up"]) == (marks, up)
        f = forecast[stage, t, k]["R"]
        if f >= 0:
            continue
        flags = set()
        if marks == "++--":
            flags.add("B")
            if up:
                flags.add("P")
        if marks == "--++":
            flags.add("C")
        if up:
            flags.add("D")
        events[t, k] = (flags, ok)
    assert not actual
    for name, r in z["groups"].items():
        selected = r["ledger"]
        for row in selected:
            t, k = row["origin"], row["city"]
            assert k in g["groups"][name]
            assert events.pop((t, k)) == (
                set(row["actions"]),
                row.get("compatible", False),
            )
            y = labels[t, k]
            x = forecast[stage, t, k]["R"]
            assert row["net"] == sign(y)
            assert row["adverse"] == sign(
                prod(2 * prices[ix(t) + j][k] - 1 for j in range(1, 7)) - 2000**6
            )
            assert row["delta"] == pytest.approx(abs(y + x / 2) - abs(y - x), abs=1e-8)
        for a in "PBCD":
            rows = [row for row in selected if a in row["actions"]]
            check_stats(rows, r["audit"][a])
            omitted = (
                [ix("2020-12")] if name == "primary" else [ix("2026-01"), ix("2026-02")]
            )
            check_stats(
                [
                    row
                    for row in rows
                    if all(abs(ix(row["origin"]) - m) >= 6 for m in omitted)
                ],
                r["excluding"][a],
            )
            if a == "P":
                check_stats(
                    [row for row in rows if row.get("compatible")], r["consistent"]
                )
            for tag, i in (("all", 0 if name == "primary" else 19), ("recent", -70)):
                start = g["windows"][i]["origin"]
                subset = [row for row in rows if row["origin"] >= start]
                s = r[tag]["scores"]
                assert s[a]["coverage"] == s["R"]["coverage"]
                assert s[a]["hits"] - s["R"]["hits"] == sum(v["net"] for v in subset)
                assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                    fsum(v["delta"] for v in subset) / r[tag]["n"], abs=1e-9
                )
    assert not events


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_whmix():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    wh = verify_book(doc)
    gz = sheet(doc, GZ)
    panel, dates, prices = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        for delay in (0, 7):
            verify(
                stage,
                g,
                forecasts,
                labels,
                prices,
                wh,
                gz,
                doc["publication_proxy"][stage][str(delay)],
                delay,
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not os.getenv("CROW_WHMIX"), reason="requires originals")
def test_whmix_sources():
    from scripts.analysis.city_resale_whmix_source import extract

    root = Path(os.environ["CROW_WHMIX"])
    book = sheet(load(LAST, SHA), SHEET)
    assert extract(root) == book
    for r in book["reports"].values():
        raw = (root / r["url"].split("/")[-1]).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        body = (
            BeautifulSoup(raw.decode("utf8"), "lxml")
            .select_one(".article-box")
            .get_text()
        )
        text = re.sub(r"\s", "", body).replace("％", "%").replace("平方米", "㎡")
        section = text[text.index("90㎡－") :].split("。")[0]
        shares = {}
        for cell in section.split("；"):
            key = (
                0
                if "以下" in cell
                else 3
                if "以上" in cell
                else 1
                if "含120" in cell
                else 2
            )
            shares[key] = cell.split("为")[-1].rstrip("%")
        assert [shares[i] for i in range(4)] == r["shares"]
        area = text.split(r["scope"])[-1].split("万㎡", 1)[1]
        match = re.match(r"[、（]([.\d万]+)套", area)
        assert r["printed"] == (match[1] if match else None)
