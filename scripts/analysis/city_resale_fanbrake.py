"""Rolling, bounded two-point projections; separate direction from calibration."""

from itertools import combinations
from math import fsum
from random import Random

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def alarm(x, h, lag):
    if not h:
        return None
    target = 6 + lag
    counts = [0] * 6
    votes = 0
    for i, j in combinations(range(6), 2):
        a, b = target - i, target - j
        # The denominator j-i is positive. Worst-case error is (a+b)/2.
        if 2 * h * (a * x[j] - b * x[i]) + a + b < 0:
            votes += 1
            counts[i] += 1
            counts[j] += 1
    if votes < 8:
        return None
    least = votes - max(counts)
    flags = "B"
    if least >= 6:
        flags = "PBD" if h * x[-1] < 0 else "PBC"
    return {"actions": flags, "votes": votes, "least": least, "speed": x[-1]}


def inputs(cal, w, lag):
    end = history(cal, w, lag)[-1]
    dates = [add_months(end, j) for j in range(-5, 1)]
    if any(d not in cal for d in dates):
        return {}
    if any(str(cal[d][0]) > w["issued_on"] for d in dates):
        raise ValueError("future input")
    return {
        k: [cal[d][1][k] - 1000 for d in dates]
        for k in w["cities"]
        if all(k in cal[d][1] for d in dates)
    }


def replay(g, cal, stage):
    lag = {"initial": 2, "revision": 1}[stage]
    tape = []
    for w in g["windows"]:
        ticks = inputs(cal, w, lag)
        rows = {}
        for k, x in ticks.items():
            r = alarm(x, w["cities"][k]["forecast_sign"]["A"], lag)
            if r:
                rows[k] = r
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def bands(seq, width):
    rng = Random(20261216)
    n = len(seq)
    blocks = [fsum((seq + seq)[i : i + width]) for i in range(n)]
    rem = n % width
    tails = [fsum((seq + seq)[i : i + rem]) for i in range(n)]
    draws = []
    for _ in range(4000):
        total = fsum(blocks[rng.randrange(n)] for _ in range(n // width))
        if rem:
            total += tails[rng.randrange(n)]
        draws.append(total / n)
    draws.sort()
    return [draws[99], draws[3899]]


def impact(c):
    f, y = c["forecast_pct"]["A"], c["observed_pct"]
    before = abs(f - y)
    return (
        c["forecast_sign"]["A"] == c["observed_sign"],
        c["observed_sign"],
        abs(f / 2 - y) - before,
        abs(-f / 2 - y) - before,
    )


def effect(by_month, count, uncertainty):
    rows = [v for batch in by_month for v in batch]
    n = len(by_month) * count
    out = {
        "n": n,
        "triggered": len(rows),
        "truth": [sum(v[1] == u for v in rows) for u in (-1, 0, 1)],
        "right": sum(v[0] for v in rows),
        "right_sum": fsum(v[2] for v in rows if v[0]),
        "wrong_sum": fsum(v[2] for v in rows if not v[0]),
        "half_delta": fsum(v[2] for v in rows) / n,
        "flip_delta": fsum(v[3] for v in rows) / n,
    }
    if uncertainty:
        for key, j in [("half", 2), ("flip", 3), ("premium", None)]:
            seq = [
                fsum(v[j] if j else v[3] - v[2] for v in batch) / count
                for batch in by_month
            ]
            out[key] = [bands(seq, width) for width in (12, 24)]
    return out


def loss(g, tape):
    report = {}
    for tag in ("primary", "other48", "market16"):
        members = g["groups"][tag]
        windows = tape if tag == "primary" else tape[19:]
        batch = report[tag] = {}
        for name, ws, keys in (
            ("all", windows, members),
            ("recent", windows[-70:], members),
            ("outside_bj", windows, [k for k in members if k != "北京"]),
        ):
            result = batch[name] = {}
            for a in "PBCD":
                events = [
                    [
                        impact(w["cities"][k])
                        for k in keys
                        if a in w["rows"].get(k, {}).get("actions", "")
                    ]
                    for w in ws
                ]
                result[a] = effect(events, len(keys), a == "P" and name == "all")
        p = batch["all"]["P"]
        batch["passed"] = (
            all(
                r["P"]["half_delta"] < 0 and r["P"]["right_sum"] <= 0
                for r in batch.values()
            )
            and max(h for _, h in p["half"]) < 0
            and p["flip_delta"] <= p["half_delta"]
        )
    return report
