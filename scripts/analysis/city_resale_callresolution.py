"""Decompose locked forecast losses within and between market calls."""

from collections import defaultdict
from datetime import date
from itertools import product
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_pmi_once import prices

ARMS = "CBY"


def validate(records, cal):
    seen = set()
    for t, k, price_month, issued, label, p, side, _ in records:
        m = date.fromisoformat(price_month + "-01")
        tick = prices(cal, m, k, 1, issued)[0] - 1000
        if bool(side) != bool(tick) or (t, k) in seen:
            raise ValueError("invalid or duplicate risk observation")
        seen.add((t, k))
        if not side:
            continue
        s = direction(tick) * side
        end = add_months(date.fromisoformat(t).replace(day=1), 6)
        target = prod(prices(cal, end, k, 6)) - 10**18
        if label != int(s * target < 0):
            raise ValueError("different reversal label")
        yield t, k, price_month, issued, label, p, s, tick, side


def split(groups):
    n = sum(map(len, groups))
    if not n:
        return None
    values = {}
    for a in ARMS:
        within, between, total = [], [], []
        for g in groups:
            residuals = [r[5][a] - r[4] for r in g]
            avg = fsum(residuals) / len(g)
            within.append(fsum((e - avg) ** 2 for e in residuals))
            between.append(len(g) * avg**2)
            total.append(fsum(e**2 for e in residuals))
        values[a] = {
            "within": fsum(within) / n,
            "between": fsum(between) / n,
            "total": fsum(total) / n,
        }
        v = values[a]
        if abs(v["total"] - v["within"] - v["between"]) > 1e-12:
            raise ValueError("unbalanced loss decomposition")
    return {
        "n": n,
        "groups": len(groups),
        "scores": values,
        "savings": {
            a: {key: v - values[a][key] for key, v in values["C"].items()} for a in "BY"
        },
    }


def ranking(groups, close):
    months = defaultdict(list)
    count = 0
    for g in groups:
        score = dict.fromkeys(ARMS, 0)
        pairs = 0
        for a, b in product([r for r in g if r[4]], [r for r in g if not r[4]]):
            if close and abs(a[7] - b[7]) > 1:
                continue
            pairs += 1
            for arm in ARMS:
                x, y = a[5][arm], b[5][arm]
                score[arm] += (x > y) + (x == y) / 2
        if pairs:
            count += pairs
            months[g[0][0]].append({k: v / pairs for k, v in score.items()})
    return {
        "pairs": count,
        "months": len(months),
        "auc": {
            arm: fsum(
                fsum(r[arm] for r in month) / len(month) for month in months.values()
            )
            / len(months)
            for arm in ARMS
        }
        if months
        else None,
    }


def section(records, validated):
    monthly = defaultdict(list)
    conflict = defaultdict(list)
    same = defaultdict(list)
    for r in records:
        monthly[r[0]].append(r)
        if r[6] < 0:
            conflict[r[0]].append(r)
    for r in validated:
        same[r[0], r[6]].append(r)
    groups = list(same.values())
    return {
        "month": split(list(monthly.values())),
        "conflict": split(list(conflict.values())),
        "same": split(groups),
        "rank": ranking(groups, False),
        "matched": ranking(groups, True),
    }


def diagnose(rows, cal):
    checked = list(validate(rows, cal))
    return {
        "all": section(rows, checked),
        "without_2021": section(
            [r for r in rows if r[0][:4] != "2021"],
            [r for r in checked if r[0][:4] != "2021"],
        ),
    }


def passes(report, main):
    for group in report.values():
        rank = group["matched"]["auc"]
        if not rank or not group["same"]:
            return False
        gain = group["same"]["savings"]["B"]["within"]
        if main:
            if gain <= 0 or rank["B"] <= max(0.5, rank["C"], rank["Y"]):
                return False
        elif gain < 0 or rank["B"] < rank["C"]:
            return False
    return True


def first(records):
    picked = {}
    for r in sorted(records, key=lambda item: item[3]):
        key = (r[1], r[2])
        if key in picked and picked[key][3] == r[3]:
            raise ValueError("tied first issuance")
        picked.setdefault(key, r)
    return list(picked.values())


def analyze(results, books):
    for section_key in ("results", "transfer"):
        for name in results["initial"][section_key]:
            both = []
            for stage in ("initial", "revision"):
                data = results[stage]
                g = data[section_key][name]["all"]["audit"]["odds"]
                rows = g["records"]
                both.extend(rows)
                samples = {"stage": rows}
                if stage == "revision":
                    samples["first"] = first(both)
                for tag, sample in samples.items():
                    report = diagnose(sample, books[int(name == "market16")])
                    s = report["all"]["month"]
                    parent = g["all" if tag == "stage" else "first"]
                    if s["n"] != parent["n"] or any(
                        abs(s["scores"][a]["total"] - parent["stats"][a]["brier"])
                        > 1e-12
                        for a in ARMS
                    ):
                        raise ValueError("different parent loss")
                    g["resolution_" + tag] = report
                    if name != "market52":
                        data["checks"][name + "_resolution_" + tag] = passes(
                            report, name in ("joint", "market16")
                        )
