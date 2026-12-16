"""Independent report calendar, inventory ledger and target reconstruction."""

import csv
from datetime import date, datetime, timedelta, timezone
from math import prod

import pytest

from tests.analysis.test_city_resale_banksweep_replay import LAST as PARENT
from tests.analysis.test_city_resale_banksweep_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import checked, extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_monthtail_pdf import CHAIN, SOURCE, SOURCE_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-monthtail-20261216-v1.json"
SHA = "0119e48605712d62cbe53f2ae71308c895f265e622d8f8315419588b2fec8752"


def reports(doc, read):
    assert doc["inputs"][SOURCE] == SOURCE_SHA
    monthly = read(SOURCE)["reports"]
    wow = read("city-resale-stockdrain-source-20261215-v1.json")["weekly_wow_pct"]
    flow = read("city-resale-turnspan-source-20261214-v1.json")["sources"]
    index = {}
    for r, f in zip(
        csv.DictReader(checked(CHAIN, doc).decode().splitlines()), flow, strict=True
    ):
        link, stamp = r["url"].split("?")
        code = link.split("_")[-2]
        assert f["code"] == code and f["sha256"] == r["sha256"]
        day = datetime.fromtimestamp(
            int(stamp.split(".")[0]) / 1000, timezone(timedelta(hours=8))
        ).date()
        ready = max(str(day), r["cover"], r["file_day"], r["listed"])
        assert r["week_end"] <= ready < r["verified_at"][:10]
        rows = {k: (monthly[code][k], v, wow[code][k]) for k, v in f["cities"].items()}
        index[code] = (r["week_end"], ready, r["vendor"], rows)
    return index


def batch(index, day, start):
    visible = sorted(
        (end, ready, k)
        for k, (end, ready, _, _) in index.items()
        if end[:7] == start[:7] and ready < day
    )
    if not visible:
        return {"status": "missing", "data": {}}
    end, _, code = visible[-1]
    d = date.fromisoformat(end)
    fresh = (d - date.fromisoformat(start)).days >= 7
    output = {"last": code, "fresh": fresh, "data": {}}
    prev = [
        k
        for stamp, _, k in visible
        if (d - date.fromisoformat(stamp)).days == 7 and index[k][2] == index[code][2]
    ]
    if d.day < 14 or not prev:
        status = (
            "cross_month" if d.day <= 7 else "short" if d.day < 14 else "missing_prior"
        )
        return dict(output, status=status)
    old = prev[-1]
    early = index[old][3]
    misses = []
    conflicts = {}
    for k, ((cum, _), (amount, yoy, *_), wow) in index[code][3].items():
        if k not in early or not cum or not early[k][0][0]:
            misses.append(k)
            continue
        x, y = early[k][0]
        if 2 * abs(x + amount - cum) > 3:
            conflicts[k] = cum - x - amount
        else:
            output["data"][k] = [y, yoy, wow]
    return dict(
        output,
        old=old,
        known=index[old][1] < start,
        missing=misses,
        conflicts=conflicts,
        status="paired",
    )


def check_opportunity(values, q):
    missed = [r for r in values if r[0] < 0]
    new = [a for _, prior, a in missed if prior == 1]
    assert q == {
        "n": len(values),
        "errors": len(missed),
        "from_right": len(new),
        "already_wrong": sum(v == -1 for _, v, _ in missed),
        "caught": {k: sum(k in a for a in new) for k in "PBCD"},
    }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_monthtail():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    index = reports(doc, read)
    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        labels = {}
        moves = {}
        matched = {}
        for i, w in enumerate(g["windows"]):
            t = w["origin"]
            m = ix(t)
            q = m - 1 - int(stage == "initial")
            assert w["issued_on"] == (t if stage == "initial" else dates[q])
            prev = panel["revision"]["windows"][i - 1] if i else None
            if prev:
                assert prev["issued_on"] == dates[m - 2]
            b = batch(index, t, dates[m - 2]) if i else None
            assert b == z["batches"][t]
            for k, c in w["cities"].items():
                v = [prices[m + d][k] for d in range(7)]
                y = labels[t, k] = (prod(v[1:]) - 10**18) / 10**16
                h = sign(c["forecast_pct"]["A"])
                if (
                    not b
                    or k not in b["data"]
                    or not h
                    or sign(prev["cities"][k]["forecast_pct"]["A"]) != h
                ):
                    continue
                start, week, change = [h * sign(x) for x in b["data"][k]]
                price = sign(prices[q][k] - 1000) == h
                act = ""
                if b["fresh"] and week == change == -1:
                    if price:
                        act = "PBC" if start == 1 else "BD" if start == -1 else "B"
                    elif start == 1:
                        act = "C"
                moves.setdefault(t, {})[k] = {
                    "actions": act,
                    "fresh": b["fresh"],
                    "signals": b["data"][k],
                    "tick": prices[q][k],
                }
                matched[t, k] = h * sign(y), h * sign(prod(v[:-1]) - 10**18), act
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        for group, q in z["signal"].items():
            for tag in ("broad", "strict"):
                check_opportunity(
                    [
                        r
                        for (t, k), r in matched.items()
                        if k in g["groups"][group]
                        and (tag == "broad" or moves[t][k]["fresh"])
                    ],
                    q[tag],
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
