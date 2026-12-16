"""Separate hindsight bounds for batch changes from contemporaneous city selection."""

from collections import defaultdict
from datetime import date
from statistics import mean, median

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_vetoshare import gain

PAIRS = ("J-N", "B-J", "B-N", "B-E", "E-J", "A-J", "D-J", "P-J")


def flags(gaps):
    # One tick of uncertainty per relative return; two in a change of gaps.
    x, y, z = gaps
    weak = z < -1
    fading = 2 * z - x - y < -4
    return {
        "B": weak and fading,
        "A": weak,
        "D": fading,
        "P": z > 1 and 2 * z - x - y > 4,
    }


def select(w, book, peer):
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, lag) for lag in (-2, -1, 0)]
    if any(
        b[t]["public_by_day"] > w["issued_on"] for t in months for b in (book, peer)
    ):
        raise ValueError("unreleased relative prices")
    if any(book[t]["ticks"].keys() & peer[t]["ticks"].keys() for t in months):
        raise ValueError("overlap with peers")
    centers = [median(v[0] for v in peer[t]["ticks"].values()) for t in months]
    cells = {}
    for k, c in w["cities"].items():
        f = c["forecast_pct"]
        p = {a: f[a] for a in "NJE"}
        p.update(dict.fromkeys("BADP", f["J"]))
        if f["J"] != f["E"]:
            s = c["forecast_sign"]["J"]
            gaps = [
                s * (book[t]["ticks"][k][0] - center)
                for t, center in zip(months, centers, strict=True)
            ]
            p.update({a: f["E"] for a, yes in flags(gaps).items() if yes})
        cells[k] = project(c, p)
    return {**w, "cities": cells}


def events(rows, clock):
    for w in rows:
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f["J"] != f["E"]:
                t = w["origin"]
                yield (
                    t,
                    tuple(clock[t][1]["reports"]),
                    k,
                    gain(c, "E", "J"),
                    f["J"] != f["B"],
                )


def ceiling(items):
    by_month = defaultdict(list)
    by_report = defaultdict(int)
    expected = 0.0
    realized = 0
    for t, pair, _, value, take in items:
        by_month[t].append((value, take))
        by_report[pair] += value
        if take:
            realized += value
    month_bound = 0
    for group in by_month.values():
        net = sum(x for x, _ in group)
        month_bound += max(0, net)
        expected += net * sum(take for _, take in group) / len(group)
    return {
        "months": len(by_month),
        "reports": len(by_report),
        "by_month": month_bound,
        "by_report": sum(max(0, v) for v in by_report.values()),
        "by_city_month": sum(max(0, v) for _, _, _, v, _ in items),
        "selected": sum(take for *_, take in items),
        "realized": realized,
        "expected": expected,
        "selection_gain": realized - expected,
    }


def shared(items):
    grouped = defaultdict(list)
    for _, pair, k, v, _ in items:
        grouped[pair, k].append(v)
    totals = defaultdict(float)
    for (pair, _), values in grouped.items():
        totals[pair] += mean(values)
    return {
        "reports": len(totals),
        "report_cities": len(grouped),
        "rows": sum(map(len, grouped.values())),
        "opposite_results": sum(min(v) < 0 < max(v) for v in grouped.values()),
        "report_bound": sum(max(0, v) for v in totals.values()),
        "report_city_bound": sum(max(0, mean(v)) for v in grouped.values()),
    }
