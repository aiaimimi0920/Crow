"""Attribute peer alarms to the unscored bridge and the two scored quarters."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_peerpivot as pivot
from .city_direction import direction
from .city_pmi_once import prices

PHASES = ("bridge", "early", "first", "last", "full")


def outcomes(cal, k, price, origin, vote, truth):
    m = date.fromisoformat(price + "-01")
    start = date.fromisoformat(origin).replace(day=1)
    gap = (start.year - m.year) * 12 + start.month - m.month
    if gap not in (1, 2):
        raise ValueError("unexpected price gap")
    seq = prices(cal, add_months(start, 6), k, gap + 6)
    a, b = prod(seq[-6:-3]), prod(seq[-3:])
    if direction((a * b - 10**18) / 10**16) != truth:
        raise ValueError("unmatched six-month direction")
    return [
        int(vote * x > 0)
        for x in (
            prod(seq[:gap]) - 1000**gap,
            prod(seq[:3]) - 10**9,
            a - 10**9,
            b - 10**9,
            truth,
        )
    ]


def metrics(pairs, i):
    monthly = Counter()
    wins = 0
    for t, row, controls in pairs:
        total = sum(v[i] for v in controls)
        wins += row[i]
        monthly[t] += row[i] - Fraction(total, len(controls))
    if not monthly:
        return None
    n = Counter(t for t, _, _ in pairs)
    gain = sum(monthly.values())
    return {
        "hits": wins,
        "expected": float(wins - gain),
        "extra": float(gain),
        "drop_best": float(gain - max([0, *monthly.values()])),
        "month_mean": float(sum(v / n[t] for t, v in monthly.items()) / len(monthly)),
        "without_2021": float(sum(v for t, v in monthly.items() if t[:4] != "2021")),
    }


def match(near, controls, margin):
    pairs = []
    used = set()
    for t, _, vote, tick, row, *_ in near:
        group = []
        for k, other, values in controls.get((t, vote), []):
            if margin is None or abs(tick - other) <= margin:
                group.append(values)
                used.add((t, k))
        if group:
            pairs.append((t, row, group))
    return {
        "n": len(pairs),
        "unique_controls": len(used),
        "origins": len({t for t, _, _ in pairs}),
        "phases": {key: metrics(pairs, i) for i, key in enumerate(PHASES)},
    }


class Study(pivot.Study):
    def audit(self, rows):
        out = super().audit(rows)
        near = []
        controls = {"far": defaultdict(list), "neither": defaultdict(list)}
        short = {(r[0], r[1]): r[-1] for r in out["bond"]["ledger"]}
        for w in rows:
            t = w["origin"]
            for k, c in w["cities"].items():
                if not c.get("pivot"):
                    continue
                f = c["forecast_sign"]
                vote = -f["A"]
                m = c["year_end"]
                tick = c["ticks"][0]
                values = outcomes(self.labels[k], k, m, t, vote, c["observed_sign"])
                if (t, k) in short and values[1] != (short[t, k] > 0):
                    raise ValueError("unmatched short outcome")
                if f["B"] == vote:
                    if f["C"] != vote:
                        near.append([t, k, vote, tick, values, m, c["issued"]])
                else:
                    tag = "far" if f["C"] == vote else "neither"
                    controls[tag][t, vote].append((k, tick, values))
        out["bridge"] = {
            "near": near,
            "hits": [sum(r[4][i] for r in near) for i in range(len(PHASES))],
            "matched": {
                tag: {
                    label: match(near, groups, margin)
                    for label, margin in (("all", None), ("one", 1), ("exact", 0))
                }
                for tag, groups in controls.items()
            },
        }
        return out

    @staticmethod
    def extra_checks(stats, transfer, checks):
        pivot.Study.extra_checks(stats, transfer, checks)
        for name, g in (("joint", stats["joint"]), ("market16", transfer["market16"])):
            for tag, group in g["all"]["audit"]["bridge"]["matched"].items():
                m = group["one"]
                score = m["phases"]["full"]
                checks[name + "_path_" + tag] = bool(
                    score
                    and 2 * score["hits"] > m["n"]
                    and min(score["drop_best"], score["without_2021"]) > 0
                )
        return {}


def overlap(initial, revision):
    def index(rows):
        by = {(r[1], r[5]): r for r in rows}
        if len(by) != len(rows):
            raise ValueError("repeated price-month alarm")
        return by

    a, b = index(initial), index(revision)
    pairs = a.keys() & b.keys()
    hits = Counter()
    for key in pairs:
        first, later = sorted([a[key], b[key]], key=lambda r: r[6])
        if (
            first[6] == later[6]
            or first[2:4] != later[2:4]
            or first[4][1] != later[4][1]
        ):
            raise ValueError("inconsistent common price alarm")
        hits.update(dict(zip(PHASES, first[4], strict=True)))
    return {"n": len(pairs), "first_hits": dict(hits)}


def reconcile(results, parent):
    pivot_prior = results["revision"]
    for scope in ("results", "transfer"):
        for name, group in pivot_prior[scope].items():
            for stage in results:
                for period in ("all", "recent"):
                    before = parent[stage][scope][name][period]["audit"]["bond"]
                    now = results[stage][scope][name][period]["audit"]["bond"]
                    if now != before:
                        raise ValueError("different peer pivot ledger")
            early = results["initial"][scope][name]["all"]["audit"]["bridge"]
            late = group["all"]["audit"]["bridge"]
            late["overlap"] = overlap(early["near"], late["near"])
