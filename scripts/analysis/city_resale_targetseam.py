"""Account for six-month sign changes after freezing the earlier forecasts."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_shockbreadth as prior
from . import city_resale_shockclock as clock
from .city_pmi_once import prices


def label(values):
    value = prod(values) - 1000 ** len(values)
    sign = int(value > 0) - int(value < 0)
    robust = sign * (prod(2 * x - sign for x in values) - 2000 ** len(values)) > 0
    return sign, robust


def edges(seq, side):
    if len(seq) != 7:
        raise ValueError("seven months required")
    e, er = label(seq[:-1])
    l, lr = label(seq[1:])
    mid = label(seq[1:-1])[0]
    both = label(seq)[0]
    a, b, u, v = [int(s == side) for s in (e, l, mid, both)]
    first = Fraction(u - a + b - v, 2)
    return (e, l), {
        "n": 1,
        "early": a,
        "late": b,
        "exit": first,
        "entry": b - a - first,
        "opposite": int(e * l < 0),
        "stable_opposite": int(e * l < 0 and er and lr),
        "lost": a * (1 - b),
        "gained": b * (1 - a),
        "stable_lost": a * (1 - b) * er * lr,
        "stable_gained": b * (1 - a) * er * lr,
    }


def totals(groups, tag, values, weight=1):
    for k, v in values.items():
        groups[tag][k] += weight * v


def panel(tape, calendar, calls, subsets, anchor):
    early = tape["revision"]
    late = tape["initial"]
    groups = defaultdict(lambda: defaultdict(Fraction))
    month = {}
    counts = {}
    for m in sorted(early.keys() & late.keys()):
        a, records, y = early[m]
        b, _, z = late[m]
        j = date.fromisoformat(m + "-01")
        if add_months(j, 2) != date.fromisoformat(b).replace(day=1) or add_months(
            j, 1
        ) != date.fromisoformat(a).replace(day=1):
            raise ValueError("invalid matched vintage")
        table = {}
        for k, side in calls[m].items():
            labels, row = edges(prices(calendar, add_months(j, 8), k, 7), side)
            if labels != (y[k], z[k]):
                raise ValueError("unmatched endpoint label")
            table[k] = row
            for name, keys in subsets.items():
                if k in keys:
                    totals(groups, name, row)
                    if a >= "2022-01":
                        totals(groups, name + "_recent", row)
        used = set()
        excess = Fraction()
        for k, (s, controls) in records.items():
            w = Fraction(1, len(controls))
            for u, tag, weight in [(k, "records", 1)] + [
                (u, "controls", w) for u in controls
            ]:
                if s != calls[m][u]:
                    raise ValueError("changed peer direction")
                row = table[u]
                totals(groups, tag, row, weight)
                if tag == "controls" and u not in used:
                    used.add(u)
                    totals(groups, "distinct", row)
                excess += (1 if k == u else -weight) * (row["late"] - row["early"])
        if records:
            month[a] = excess
            counts[a] = len(records)
    for tag, field in [("early", "fixed_E"), ("late", "fixed_L")]:
        if groups["records"][tag] - groups["controls"][tag] != Fraction(
            anchor["groups"][field]["net"]
        ):
            raise ValueError("earlier pair selection drift")
    years = defaultdict(Fraction)
    for t, v in month.items():
        years[t[:4]] += v
    return {
        "totals": {
            tag: {k: str(v) for k, v in stats.items()} for tag, stats in groups.items()
        },
        "monthly": {k: [counts[k], str(v)] for k, v in month.items()},
        "equal_month": float(mean(v / counts[k] for k, v in month.items())),
        "without_two_months": str(sum(sorted(month.values())[:-2])),
        "without_two_years": str(sum(sorted(years.values())[:-2])),
    }


class Study(clock.Study):
    def __init__(self):
        super().__init__()
        self.calls = {}

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        stage, _, panels = book[0]
        if stage == "revision":
            family = (
                "joint"
                if windows is not panels["current"]
                else "market" + str(len(ids))
            )
            self.calls[family] = {
                clock[w["origin"]]["reference_month"]: {
                    k: prior.snapshot(c)[0] for k, c in w["cities"].items()
                }
                for w in rows
            }
        return rows

    def attribute(self, results, books, proxy):
        anchors = self.audit_clocks(results)
        out = {}
        for family, tape in self.tapes.items():
            cal = books[family == "market16"]
            subsets = {"all": cal[min(cal)]["ticks"].keys()}
            if family == "joint":
                for tag in ("primary", "external"):
                    subsets[tag] = proxy[tag]["revision"]["windows"][-1][
                        "cities"
                    ].keys()
            out[family] = panel(tape, cal, self.calls[family], subsets, anchors[family])
        return out
