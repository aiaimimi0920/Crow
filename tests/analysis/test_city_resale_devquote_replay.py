import json
import os
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from math import prod
from pathlib import Path
from statistics import median

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_bulltwin_replay import LAST as PARENT
from tests.analysis.test_city_resale_bulltwin_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-devquote-20261216-v1.json"
SHA = "f83ddfcf86c057987c62bf09b8faade0692b2922f2cd28b344a54548d7f7e059"


KEYS = ("primary", "other48", "market16")


FACTS = "docs/analysis/six-month/CITY_RESALE_DEVQUOTE_SOURCES_20261216.json"
CACHE = os.environ.get("CROW_DEVQUOTE_CACHE")


def data(doc):
    def read(name):
        b = (ROOT.parents[1] / name).read_bytes()
        assert sha256(b).hexdigest() == doc["sources"][name]
        return json.loads(b)

    src = read(FACTS)
    bank = "docs/analysis/six-month/CITY_RESALE_CITYBANK_SOURCES_20261216.json"
    assert src["calendar_sha"] == doc["sources"][bank]
    return read(bank)["days"], src["companies"]


@pytest.mark.skipif(
    not CACHE or not (ROOT / LAST).exists(),
    reason="requires original developer cache and receipt",
)
def test_filing_and_sessions():
    from pypdf import PdfReader

    days, src = data(load(LAST, SHA))
    root = Path(CACHE)

    def pdf(name, meta):
        file = root / (name + ".pdf")
        assert sha256(file.read_bytes()).hexdigest() == meta["sha256"]
        assert meta["url"].startswith("https://static.cninfo.com.cn/finalpage/")
        reader = PdfReader(file)
        for term, i in meta["matches"].items():
            assert term in "".join(reader.pages[i - 1].extract_text().split())

    total = monthly = 0
    assert len(src) == 12 and [k for k, v in src.items() if not v["eligible"]] == [
        "000631"
    ]
    for code, v in src.items():
        rec = v["filing"]
        assert rec["url"].split("/")[-2] < "2011-06-01"
        pdf(code, rec)
        (address,) = [a for a in rec["matches"] if a.startswith("办公地址")]
        assert (v["candidate"] in address) == v["eligible"]
        if not v["eligible"]:
            assert "cents" not in v and "长春" in address
            continue
        prices = {}
        month = {}
        sym = ("sh" if code[0] == "6" else "sz") + code
        for tag, meta in v["raw"].items():
            b = (root / (code + "-" + tag + ".json")).read_bytes()
            assert sha256(b).hexdigest() == meta["sha256"]
            name = "month" if tag == "month" else "day"
            assert "param=" + sym + "," + name + "," in meta["url"]
            rows = json.loads(b)["data"][sym][name]
            if tag == "dec":
                assert [d[0] for d in rows] == [
                    x for x in days if "2024-12-01" <= x < "2024-12-18"
                ]
                assert all(
                    prices[d] == [100 * Fraction(o), 100 * Fraction(c)]
                    for d, o, c, *_ in rows
                )
                continue
            target = month if tag == "month" else prices
            for d, o, c, h, l, vol, *_ in rows:
                assert d not in target and Fraction(vol) > 0
                assert (
                    Fraction(l)
                    <= min(Fraction(o), Fraction(c))
                    <= max(Fraction(o), Fraction(c))
                    <= Fraction(h)
                )
                target[d] = [Fraction(o) * 100, Fraction(c) * 100]
        assert prices == v["cents"] and set(prices) <= set(days)
        grouped = defaultdict(list)
        for d in sorted(prices):
            grouped[d[:7]].append(d)
        if code == "600322":
            pdf("600322-resume", v["suspension"])
            assert grouped.pop("2024-12") == [
                x for x in days if "2024-12-01" <= x < "2024-12-18"
            ]
        assert month == {
            v[-1]: [prices[v[0]][0], prices[v[-1]][1]] for v in grouped.values()
        }
        total += len(prices)
        monthly += len(month)
    assert (total, monthly) == (40259, 2003)


def rebuild(days, src, lo, hi):
    dates = [d for d in days if lo <= d < hi]
    cities = defaultdict(list)
    for v in src.values():
        if v["eligible"]:
            cities[v["candidate"]].append(v["cents"])
    keys = [
        k for k, stocks in cities.items() if all(d in p for d in dates for p in stocks)
    ]
    out = {}
    if len(keys) >= 5 and len(dates) >= 10:
        out = {k: [0, 0] for k in keys}
        for d in dates:
            rates = {
                k: median(Fraction(p[d][1], p[d][0]) for p in cities[k]) for k in keys
            }
            for k, rate in rates.items():
                rival = median(v for j, v in rates.items() if k != j)
                out[k][0] += (rate > 1) - (rate < 1)
                out[k][1] += (rate > rival) - (rate < rival)
    return {
        "interval": [lo, hi],
        "sessions": dates,
        "complete": sorted(keys),
        "votes": out,
    }


def verify_metrics(q, s, seq, keys, rows, fs, truth):
    for name, batch in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        v = q[name]
        check_scores(v, keys, batch, fs, s, truth, rows)
        part = [r for (t, k), r in rows.items() if t >= batch[0]]
        for a, p in v["audit"].items():
            assert [p[x] for x in ("n", "net", "adverse")] == totals(
                [r for r in part if a in r["actions"]]
            )


def verify_pairs(groups, result):
    for group, rows in groups.items():
        for z in result.values():
            q = z[group]
            assert q["paired"] == combine(rows)
            for a in "BCD":
                assert q["other"][a] == combine(
                    [{**r, "actions": "P"} for r in rows if a in r["actions"]]
                )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_devquote():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    days, src = data(doc)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        windows = g["windows"]
        records = {}
        for i, w in enumerate(windows[20:], 20):
            prev = windows[i - 1]
            t = w["origin"]
            q = rebuild(days, src, prev["issued_on"], w["issued_on"])
            assert q == z["quotes"][t]
            for k in w["cities"]:
                if not fs[s, prev["origin"], k]["R"] > 0 > fs[s, t, k]["R"]:
                    continue
                counts = []
                for name in ("joint", "market16"):
                    ids = set(g["groups"][name]) - {k}
                    counts.append([sum(fs[s, t, j]["R"] < 0 for j in ids), len(ids)])
                weak = all(a > n / 2 for a, n in counts)
                score = q["votes"].get(k)
                acts = set()
                if score:
                    a, b = score
                    if a > 0 and b > 0:
                        acts.add("D")
                        if weak:
                            acts.add("P")
                    if weak and b > 0:
                        acts.add("B")
                    if weak and a > 0:
                        acts.add("C")
                records[t, k] = (
                    counts,
                    weak,
                    score,
                    acts,
                    w["issued_on"],
                    w["reference_month"],
                )
        for group in KEYS:
            keys = g["groups"][group]
            seq = [w["origin"] for w in windows if keys[0] in w["cities"]]
            q = z[group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert rows.keys() == {(t, k) for t, k in records if k in keys} and len(
                rows
            ) == len(q["ledger"])
            for (t, k), r in rows.items():
                assert (
                    r["counts"],
                    r["weak"],
                    r["score"],
                    set(r["actions"]),
                    r["issued"],
                    r["month"],
                ) == records[t, k]
                assert r["stage"] == s and r["forecast"] == fs[s, t, k]["R"]
                assert r["net"] == sign(truth[t, k])
                d = (
                    prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                assert r["adverse"] == (d > 0) - (d < 0)
            verify_metrics(q, s, seq, keys, rows, fs, truth)
            for name, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                part = [r for (t, k), r in rows.items() if t >= batch[0]]
                for a, result in q[name]["flow"].items():
                    eligible = [
                        r
                        for r in part
                        if (a not in ("weak", "both") or r["weak"])
                        and (a not in ("quoted", "both") or r["score"])
                    ]
                    assert totals(eligible) == result
            groups[group].extend(rows.values())
    verify_pairs(groups, doc["publication_proxy"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
