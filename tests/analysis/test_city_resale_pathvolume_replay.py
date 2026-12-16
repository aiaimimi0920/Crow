"""Rebuild report selection, city breadth, random-allocation and score panels."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathlocal_replay import LAST as LOCAL
from tests.analysis.test_city_resale_pathlocal_replay import SHA as LOCAL_SHA

LAST = "city-resale-pathvolume-20261216-v1.json"
SHA = "4ccf97f0911949578af3518e6a4bdba2ee78d72765270cf53240c26d9359ec8a"


def reports(doc, key):
    name = f"docs/analysis/six-month/CITY_RESALE_{key}_SOURCES_20261214.json"
    return load(ROOT.parents[1] / name, doc["sources"][name])["reports"]


def by_date(r):
    link = datetime.fromtimestamp(r["stamp"] / 1000, timezone(timedelta(hours=8)))
    code = date.fromisoformat(r["id"][2:10])
    return max(
        str(link.date()),
        str(code),
        *(r[k][:10] for k in ("date", "issued", "created", "modified")),
    )


def ballot(t, weekly, monthly):
    candidates = []
    for r in weekly:
        if r["status"] != "candidate" or r["date"][:7] != t[:7]:
            continue
        assert by_date(r) <= r["visible"] < t
        candidates.append(
            (r["month"] == int(t[5:7]), r["issued"], r["visible"], r["id"], r)
        )
    available = [
        r
        for r in monthly
        if r["status"] == "matched"
        and r["created"]
        and ix(r["month"]) == ix(t) - 2
        and by_date(r) < t
    ]
    assert not (candidates and available)
    if candidates:
        r = max(candidates)[-1]
        kind, key = "weekly", r["id"]
        rows = {
            k: (a, b)
            for k, (_, _, d, a, b) in r["rows"].items()
            if d and d > 0 and None not in (a, b)
        }
    elif available:
        (r,) = available
        kind, key = "monthly", r["month"]
        rows = {
            k: (int(a[:-1]), int(b[:-1]))
            for k, (area, a, b) in r["rows"].items()
            if area
            and float(area) > 0
            and a
            and b
            and all(v.endswith("%") and v[:-1].lstrip("-").isdigit() for v in (a, b))
        }
    else:
        return None, None, {}
    votes = {}
    if len(rows) >= 5:
        for k, (a, b) in rows.items():
            h = sign(b)
            for j, x in enumerate((a, b)):
                peers = sorted(v[j] for name, v in rows.items() if name != k)
                diff = 2 * x - peers[len(peers) // 2] - peers[(len(peers) - 1) // 2]
                if sign(diff) != h:
                    h = 0
            votes[k] = h
    return kind, key, votes


def verify_audit(rows, ref):
    assert ref["n"] == len(rows)
    assert ref["errors"] == sum(y == 1 for _, _, y, _ in rows)
    assert ref["opportunities"] == sum(y == 1 and "B" in a for _, _, y, a in rows)
    for arm in "PBCD":
        net = [y for _, _, y, a in rows if arm in a]
        assert ref["arms"][arm] == {"n": len(net), "net": sum(net)}
    groups = defaultdict(list)
    for t, h, y, a in rows:
        if "C" in a:
            groups[t, h].append((y, "P" in a))
    best = 0
    expected = Fraction()
    for vals in groups.values():
        s = sum(p for _, p in vals)
        plus = sum(y == 1 for y, _ in vals)
        minus = sum(y == -1 for y, _ in vals)
        best += min(s, plus) - max(0, s + minus - len(vals))
        expected += Fraction(s * (plus - minus), len(vals))
    assert ref["best"] == best and abs(ref["expected"] - float(expected)) < 1e-12


def verify(g, local, z, prices, editions):
    stats = defaultdict(list)
    matched = defaultdict(list)
    groups = {
        **g["groups"],
        "beijing": ["北京"],
        "rest": set(g["groups"]["joint"]) - {"北京"},
    }
    for i, (w, ref, table) in enumerate(
        zip(g["windows"], local, z["tables"], strict=True)
    ):
        t = ix(w["origin"])
        kind, key, votes = editions[w["origin"]]
        assert (kind, key, votes) == (table["kind"], table["key"], table["votes"])
        assert table["origin"] == w["origin"] == ref["origin"]
        assert table["matched"].keys() == ref["rows"].keys() & votes.keys()
        outside = not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(t - 5, t + 6)
        )
        for k, c in w["cities"].items():
            call = c["forecast_pct"]["A"]
            h = sign(call)
            y = (prod(prices[t + j][k] for j in range(1, 7)) - 10**18) / 10**16
            net = -h * sign(y)
            moves = ""
            if k in table["matched"]:
                row = ref["rows"][k]
                b, alert = votes[k] * h < 0, row[5] * 3 >= 1
                flags = (alert and b, b, alert, b and row[5] > row[1])
                moves = "".join(a for a, yes in zip("PBCD", flags, strict=True) if yes)
                assert moves == table["matched"][k]
                for name, ids in groups.items():
                    if k in ids:
                        matched[name, kind].append((key, h, net, moves))
            for group, ids in g["groups"].items():
                if k not in ids or (i < 19 and group != "primary"):
                    continue
                for arm in "PBCD":
                    f = -call / 2 if arm in moves else call
                    for tag, use in (
                        ("all", True),
                        ("recent", i >= 105),
                        ("outside", outside),
                    ):
                        if use:
                            stats[group, tag, arm].append(
                                (sign(f) == sign(y), bool(sign(f)), abs(f - y))
                            )
    for group in groups:
        for kind in ("weekly", "monthly"):
            verify_audit(matched[group, kind], z["confirmation"][group][kind])
    for (group, tag, arm), rows in stats.items():
        ref = z["audit" if tag == "outside" else "results"][group][tag]
        v = ref["scores"][arm]
        a, b, c = zip(*rows, strict=True)
        assert (len(rows), sum(a), sum(b)) == (ref["n"], v["hits"], v["directional_n"])
        assert abs(fsum(c) / len(rows) - v["mae_pp"]) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_volume_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][LOCAL] == LOCAL_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(LOCAL)["publication_proxy"]
    _, prices = tables(read)
    w, m = reports(doc, "PULSE"), reports(doc, "MONTHLY")
    dates = [r["pdf"][0] for r in w + m if r.get("pdf")]
    assert doc["earliest_volume_pdf"] == min(dates)
    editions = {
        r["origin"]: ballot(r["origin"], w, m) for r in panel["initial"]["windows"]
    }
    for stage, z in doc["publication_proxy"].items():
        assert max(r["issued_on"] for r in panel[stage]["windows"]) < min(dates)[:10]
        verify(panel[stage], prior[stage]["forecasts"], z, prices, editions)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
