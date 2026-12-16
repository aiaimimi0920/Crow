"""Separate changes of precision from changes of source, and test the previous year's base."""

from fractions import Fraction

import numpy as np

from .city_paired_study import month_counts
from .city_resale_flatfill import history
from .city_resale_historyfloor import limits
from .city_resale_yearmean import estimates, level, series, update


def rounded(v):
    return int(v + Fraction(1, 2))


def turns(j, rows, avg):
    return all((a - q[-1][1]) * j > 1 for a, q in zip(avg, rows, strict=True))


def decide(j, now, past, reported):
    if not j:
        return ""
    if not all(level(q, -j) for q in now):
        return ""
    against = all(level(q, -j) for q in past)
    favorable = all(level(q, j) for q in past)
    avg = reported if reported is not None else [rounded(estimates(t)[1]) for t in now]
    delta = turns(j, now, avg)
    return "".join(
        a
        for a, f in zip(
            "PABCD",
            (delta and against, delta, delta and favorable, against, True),
            strict=True,
        )
        if f
    )


def same_precision(c, now, reported):
    j = c["forecast_sign"]["J"]

    def action(avg):
        return bool(
            j
            and level(now[0], j)
            and all(j * (v - 1000) > 0 for v in avg)
            and turns(j, now, avg)
        )

    values = [estimates(t) for t in now]
    matches = {"printed": action(reported)}
    for tag, q in zip("AB", zip(*values, strict=True), strict=True):
        matches[tag] = action(q)
        matches[tag + "_round"] = action([rounded(v) for v in q])
    if (
        any((a in c["flags"]) != matches[a] for a in "AB")
        or ("P" in c["flags"]) != matches["printed"]
    ):
        raise ValueError("different original actions")
    return matches


def replay(g, cal, lag, panels, printed):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        prev = m.replace(year=m.year - 1)
        ready = m.year >= 2014 and m.month >= 3
        if ready and any(
            str(cal[v.replace(month=i)][0]) > w["issued_on"]
            for v in (m, prev)
            for i in range(1, m.month + 1)
        ):
            raise ValueError("future source")
        cells = {}
        for k, c in w["cities"].items():
            flags = ""
            matches = None
            if ready:
                kinds = ("resale", "new")
                now = [series(panels[a], m, k) for a in kinds]
                old = [series(panels[a], prev, k) for a in kinds]
                official = None
                if m.year >= 2023:
                    official = [printed[m]["ticks"][a][k] for a in kinds]
                    matches = same_precision(c, now, official)
                flags = decide(c["forecast_sign"]["J"], now, old, official)
            cells[k] = {**update(c, flags), "matches": matches}
        tape.append({**w, "plans": {"ready": ready}, "cities": cells})
    return tape


def decompose(seq, keys):
    result = {}
    for arm in "AB":
        rounded_arm = arm + "_round"
        records = []
        for w in seq:
            for k in keys:
                c = w["cities"][k]
                q = c["matches"]
                if not q:
                    continue
                raw, matched, official = [
                    int(q[a]) for a in (arm, rounded_arm, "printed")
                ]
                if raw == matched == official:
                    continue
                gain = -c["observed_sign"] * c["forecast_sign"]["J"]
                records.append([w["reference_month"], k, raw, matched, official, gain])
        result[arm] = {
            "events": records,
            "rounding": sum((b - a) * g for _, _, a, b, p, g in records),
            "source": sum((p - b) * g for _, _, a, b, p, g in records),
        }
    return result


def unique(results, key):
    out = {}
    for arm in "AB":
        changes: dict[tuple, set[int]] = {}
        for g in results.values():
            for m, k, *vals in g["base"][key]["precision"][arm]["events"]:
                a, b, p = vals[:3]
                changes.setdefault((m, k), set()).update(
                    i for i, yes in enumerate((a != b, b != p, a != p)) if yes
                )
        out[arm] = [sum(i in ids for ids in changes.values()) for i in range(3)]
    return out


def audit(seq, keys):
    days = tuple(w["origin"] for w in seq)
    draws = {str(q): month_counts(days, q) for q in (12, 24)}
    rows = [[w["cities"][k] for k in keys] for w in seq]
    scope = {}
    for a in "PABCD":
        mask = np.array(
            [
                [
                    a in c["flags"]
                    and c["forecast_sign"]["J"] * c["observed_sign"] == -1
                    for c in line
                ]
                for line in rows
            ]
        )
        z = limits(days, mask, draws)
        z["actions"] = sum(a in c["flags"] for line in rows for c in line)
        scope[a] = z
    expected = Fraction(0)
    for line in rows:
        for j in (-1, 1):
            pool = [
                c for c in line if "A" in c["flags"] and c["forecast_sign"]["J"] == j
            ]
            if pool:
                expected += Fraction(
                    sum("P" in c["flags"] for c in pool)
                    * (-j)
                    * sum(c["observed_sign"] for c in pool),
                    len(pool),
                )
    return {
        "scope": scope,
        "eligible": sum(w["plans"]["ready"] for w in seq),
        "expected": str(expected),
        "precision": decompose(seq, keys),
    }


def check(z, d):
    net = z["all"]["added"]["P"]["net"]
    return net > Fraction(d["expected"]) and all(
        net > z["all"]["added"][a]["net"] for a in "ABCD"
    )
