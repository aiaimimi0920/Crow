"""Second GJ replay from source rows, dated notices, and rational interval corners."""

import json
from datetime import date, timedelta
from fractions import Fraction
from hashlib import sha256
from itertools import product

import pytest

from tests.analysis.test_city_resale_bjshift_replay import LAST as PARENT
from tests.analysis.test_city_resale_bjshift_replay import (
    ROOT,
    ix,
    load,
    middle,
    outcomes,
    to_list,
    verify_stats,
)
from tests.analysis.test_city_resale_bjshift_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import tables
from tests.analysis.test_city_resale_mtdpace_replay import checks as validate
from tests.analysis.test_city_resale_mtdpace_replay import reports

LAST = "city-resale-gjshift-20261216-v1.json"
SHA = "fcb8fc5251b463b9b8b1e141816f9be96354452cc3d3536d3d2adb51b2b80f50"
CAL = "docs/analysis/six-month/CITY_RESALE_WORKFLOW_SOURCES_20261215.json"


def triplet(index, t):
    possible = [
        (d, r, c) for c, (d, r, _, _) in index.items() if ix(d) + 1 == ix(t) and r < t
    ]
    if not possible:
        return []
    end, _, last = max(possible)
    if int(end[8:]) < 28:
        return []
    vendor = index[last][2]
    selected = []
    for gap in (14, 7, 0):
        pool = [
            (r, c)
            for d, r, c in possible
            if index[c][2] == vendor and int(d[8:]) + gap == int(end[8:])
        ]
        if not pool:
            return []
        selected.append(max(pool))
    if not selected[0][0] < selected[1][0] < selected[2][0]:
        return []
    return [c for _, c in selected]


def periods(t, start, end, notices):
    d = date.fromisoformat(start).replace(day=1)
    n = notices[start[:4]]
    assert n["public"] < t
    days = [{"C": 0, "B": 0, "W": 0} for _ in range(2)]
    while str(d) <= end:
        x = days[int(str(d) > start)]
        x["C"] += 1
        x["B"] += int(d.weekday() < 5)
        x["W"] += int(
            str(d) in n["makeup"] or (d.weekday() < 5 and str(d) not in n["leave"])
        )
        d += timedelta(days=1)
    return days


def eligible(quality, codes, k, loose):
    for i, c in enumerate(codes):
        r = quality[c][k]
        if r["reject"]:
            return False
        if not loose and i and (r["prev"] != codes[i - 1] or r["extra"]):
            return False
    return True


def comparison(older, current):
    center = []
    flags = []
    for j, pair in enumerate(current):
        low, high = [middle([x[j][i] for x in older]) for i in (0, 1)]
        center.append([low, high])
        flags.append(int(pair[0] > max(high, 1)) - int(pair[1] < min(low, 1)))
    flags.append(flags[0] if len(set(flags)) == 1 else 0)
    return {"center": to_list(center), "signals": flags}


def rebuild(index, dates, notices, loose):
    quality = validate(index)
    archive = {}
    computed = {}
    for t in dates:
        codes = triplet(index, t)
        if not codes:
            continue
        first, mid, last = [index[c] for c in codes]
        vendor = last[2]
        days = periods(t, first[0], last[0], notices)
        shared = first[3].keys() & mid[3].keys() & last[3].keys()
        rows = {}
        archive[t] = {
            "codes": codes,
            "vendor": vendor,
            "common": len(shared),
            "days": days,
            "rows": rows,
        }
        for k in shared:
            e, f = first[3][k][0][0], last[3][k][0][0]
            if not eligible(quality, codes, k, loose) or not 0 < e < f:
                continue
            intervals = []
            for key in "WCB":
                a, b = [d[key] for d in days]
                corners = [
                    Fraction((y - x) * a, x * b)
                    for x, y in product([2 * e - 1, 2 * e + 1], [2 * f - 1, 2 * f + 1])
                ]
                intervals.append([min(corners), max(corners)])
            history = sorted(
                q
                for q, r in archive.items()
                if q < t and r["vendor"] == vendor and k in r["rows"]
            )
            current = rows[k] = {"history": history, "ratios": to_list(intervals)}
            if len(history) >= 3:
                current.update(comparison([computed[q, k] for q in history], intervals))
            computed[t, k] = intervals
    return archive


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gj_transfer():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    index = reports(doc, read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    data = (ROOT.parents[1] / CAL).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][CAL]
    notices = json.loads(data)["notices"]
    for variant in ("strict", "loose"):
        batches = rebuild(
            index,
            [w["origin"] for w in panel["initial"]["windows"]],
            notices,
            variant == "loose",
        )
        assert batches == doc["batches"][variant]
        for stage, g in panel.items():
            z = doc["publication_proxy"][stage]
            if variant == "loose":
                z = z["loose"]
            moves = {}
            for w in g["windows"]:
                t = w["origin"]
                for k, r in batches.get(t, {}).get("rows", {}).items():
                    if len(r["history"]) < 3:
                        continue
                    f = w["cities"][k]["forecast_pct"]["A"]
                    flags = "".join(
                        a
                        for a, s in zip("PBCD", r["signals"], strict=True)
                        if s * f < 0
                    )
                    moves.setdefault(t, {})[k] = {"actions": flags}
            assert moves == z["rows"]
            verify_stats(z, g, outcomes(stage, g, prices, dates), moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
