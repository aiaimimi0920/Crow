"""Rebuild joint credit and local signals from the dated original columns."""

import json
import os
from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
from math import fsum
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_labor_replay import (
    BASE,
    GROUPS,
    LAYER,
    MIRROR,
    ROOT,
    SPAN,
    cap_values,
    context,
    ix,
    load,
    outcomes,
    plans,
    references,
    sign,
)
from tests.analysis.test_city_resale_sectorjoint_replay import LAST as JOINT
from tests.analysis.test_city_resale_sectorjoint_replay import verify_ledger
from tests.analysis.test_city_resale_sectorrate_replay import RATES
from tests.analysis.test_city_resale_sectorwatch_replay import calendar, table

LAST = "city-resale-askcredit-20261217-v1.json"
SHA = "dd87e8a2990b33181e2e00933f91f7956445ca02ed6be33279b7b8891b2d221b"
NEWS = "docs/analysis/six-month/CITY_RESALE_ASKTURN_SOURCES_20261215.csv"
WEEKS = "docs/analysis/six-month/CITY_BEIJING_OWNER_QUOTE_SOURCES_20261213.csv"
DIRECT = {"5451179", "8803365", "8816792", "8943291", "8967828"}
DAY = date.fromisoformat


@pytest.mark.skipif(
    not os.getenv("CROW_ASK_ORIGINAL") or not os.getenv("CROW_ASK_REPEAT"),
    reason="requires article snapshots",
)
def test_same_article_text():
    from lxml import html

    def body(data):
        enc = "utf8" if b"utf-8" in data[:500].lower() else "gb18030"
        dom = html.fromstring(data.decode(enc, errors="replace"))
        (para,) = dom.xpath("//*[@class='left_zw']")
        return "".join(para.text_content().split())

    checked = set()
    for r in table(NEWS):
        name = r["id"] + ".article"
        raw = (Path(os.environ["CROW_ASK_ORIGINAL"]) / name).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        text = body(raw)
        assert r["anchor"] in text and r["volume_anchor"] in text
        if r["id"] in DIRECT:
            f = Path(os.environ["CROW_ASK_REPEAT"]) / name
            meta = json.loads(f.with_suffix(".json").read_bytes())
            assert meta["url"] == r["url"] and meta["taken_at"][:10] == "2026-12-17"
            assert sha256(f.read_bytes()).hexdigest() == meta["sha256"]
            assert body(f.read_bytes()) == text
            checked.add(r["id"])
    assert checked == DIRECT


def sources(issued):
    news, weekly = table(NEWS), {DAY(r["end"]): r for r in table(WEEKS)}
    loans = {
        ix(r["quarter"][:4] + "-" + str(int(r["quarter"][-1]) * 3).zfill(2)): r
        for r in table(RATES)
        if r["rate_pct"]
    }
    for t, when in issued.items():
        day = DAY(t)
        eligible = {i for i, v in loans.items() if v["strict"] < when}
        last = max(eligible)
        chain = (
            [loans[last - 3], loans[last]]
            if last >= ix(t) - 5 and last - 3 in eligible
            else []
        )
        for k in ("北京", "深圳"):
            rs = [
                r
                for r in news
                if r["city"] == k
                and r["period"] != "L"
                and ix(r["published"]) + int(r["published"][8:] >= "12") == ix(t)
            ]
            observed = [(int(r["quote"]), int(r["volume"] or 0)) for r in rs]
            days = [r["published"] for r in rs]
            end = None
            if k == "北京" and "2020-01" <= t[:7] <= "2022-07":
                eligible_weeks = [
                    j
                    for j, w in weekly.items()
                    if 1 < (day - j).days <= 28 and w["listed"] < t
                ]
                if eligible_weeks:
                    b = max(eligible_weeks)
                    a = b - timedelta(days=28)
                    if a in weekly:
                        stamps = [
                            weekly[j][key]
                            for j in (a, b)
                            for key in ("listed", "cover")
                        ]
                        if max(stamps) < t:
                            end = str(b)
                            days.extend(stamps)
                            x, y = [
                                int(weekly[b][key]) - int(weekly[a][key])
                                for key in ("quote_bp", "units")
                            ]
                            observed.append((sign(x) if abs(x) > 1 else 0, sign(y)))
            sides = {x for x, y in observed}
            moves = {y for x, y in observed if y}
            if len(sides) != 1 or len(moves) != 1 or not all(sides):
                continue
            q, v = sides.pop(), moves.pop()
            assert (q, v) in observed and max(days) < t
            bp = None
            if chain:
                old, new = [int(r["rate_pct"].replace(".", "")) for r in chain]
                bp = new - old
            direct = [r["id"] for r in rs if r["id"] in DIRECT]
            result = {
                "by": max(days),
                "quote": q,
                "volume": v,
                "direct": direct,
                "week_end": end,
                "ids": [r["id"] for r in rs],
                "quarters": [r["quarter"] for r in chain],
                "bp": bp,
                "weekly": end is not None,
                "news": any(r["volume"] for r in rs),
                "issued": when,
            }
            for field, n in (("actions", 0), ("delayed", 7)):
                choices = set()
                if v < 0 and (day - DAY(max(days))).days > n:
                    if q < 0:
                        choices.add("A")
                        if direct:
                            choices.add("D")
                    if (
                        bp is not None
                        and bp >= 2
                        and all((DAY(when) - DAY(r["strict"])).days > n for r in chain)
                    ):
                        choices.add("V")
                        if q < 0:
                            choices.add("B")
                            if direct:
                                choices.update("PH")
                            if end:
                                choices.add("W")
                            if result["news"]:
                                choices.add("N")
                result[field] = "".join(x for x in "PHBNWDAV" if x in choices)
            yield (t, k), result


def verify(q, seq, values, truth, info):
    rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(rows) == len(q["ledger"])
    assert rows.keys() == info.keys() & values.keys()
    for j, r in rows.items():
        assert r["base"] == values[j]["joint"]
        assert r["y"] == pytest.approx(truth[j], abs=1e-10)
        assert {k: r[k] for k in info[j]} == info[j]
    for tag, ts in (("all", seq), ("recent", seq[-70:])):
        group = q[tag]
        base = {j: v["joint"] for j, v in values.items() if j[0] >= ts[0]}
        assert group["n"] == len(base)
        for a, z in group["arms"].items():
            events = {j for j in rows if j in base and a in info[j]["actions"]}
            edits = {j for j in events if sign(base[j]) > 0}
            changed = {**base, **{j: base[j] / (2 if a == "H" else -2) for j in edits}}
            hits = sum(sign(x) == sign(truth[j]) for j, x in changed.items())
            coverage = sum(sign(x) != 0 for x in changed.values())
            assert (len(events), len(edits), hits, coverage) == (
                z["signals"],
                z["moves"],
                z["hits"],
                z["coverage"],
            )
            mae = fsum(abs(truth[j] - x) for j, x in changed.items()) / len(changed)
            assert z["mae"] == pytest.approx(mae, abs=1e-10)
            gains = {j: 0 if a == "H" else -sign(truth[j]) for j in edits}
            assert sum(gains.values()) == z["net"]
            cities = Counter()
            for j, n in gains.items():
                cities[j[1]] += n
            assert dict(cities) == z["city"]
            assert (
                sum(n for j, n in gains.items() if a in info[j]["delayed"])
                == z["delayed_net"]
            )
            quarters = (
                {v for j in edits for v in info[j]["quarters"]}
                if a not in "AD"
                else set()
            )
            assert z["drop_report"] == min(
                sum(n for j, n in gains.items() if v not in info[j]["quarters"])
                for v in quarters | {None}
            )
            assert z["drop_six"] == min(
                sum(n for j, n in gains.items() if j[0] not in ts[i : i + 6])
                for i in range(len(ts) - 5)
            )
        pool = [
            j for j in rows if j in base and base[j] > 0 and "A" in info[j]["actions"]
        ]
        assert len({k for t, k in pool}) <= 1
        assert group["random_B"] == pytest.approx(
            -sum(sign(truth[j]) for j in pool)
            * group["arms"]["B"]["moves"]
            / max(1, len(pool))
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_askcredit():
    doc = load(LAST, SHA)

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    base, mirror, span, prior = map(read, (BASE, MIRROR, SPAN, JOINT))
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        info = dict(sources(issued))
        for group in GROUPS:
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            references(values, base[s][group], {"fold": "D"})
            verify_ledger(prior[s][group], seq, keys, issued, values, truth, calendar())
            verify(doc["publication_proxy"][s][group], seq, values, truth, info)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
