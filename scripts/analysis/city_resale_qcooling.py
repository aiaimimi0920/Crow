"""Test the effect of a start-date exclusion on financial pressure warnings."""

from datetime import date, timedelta
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_credit import BREAKS
from .city_fold_harness import project
from .city_resale_qrollcredit import change, decide, estimate, expression
from .city_resale_vetoshare import gain, spread

PAIRS = ("J-N", "B-J", "B-N", "E-J", "E-N", "B-E", "D-J", "R-J", "H-J", "P-J")


def slope(cal, day, info, lag):
    if not info["sign"]:
        return None
    m = date.fromisoformat(info["month"] + "-01")
    earlier = add_months(m, -lag)
    if any(add_months(earlier, -14) < cut <= m for cut in BREAKS):
        return None
    sums, terms = expression(cal, date.fromisoformat(day) - timedelta(days=1))
    before = change(sums, earlier, 3)
    now = change(sums, m, 3)
    if before is None or now is None:
        return None
    diff = now.copy()
    diff.subtract(before)
    return {"prior": estimate(terms, before), "delta": estimate(terms, diff)}


def action(c, old, info, quarter, month):
    f = c["forecast_pct"]
    s = c["forecast_sign"]["J"]
    p = {"J": f["J"], "N": f["N"], **dict.fromkeys("DEBRHP", f["J"])}
    extended = bool(info and s and s == c["forecast_sign"]["N"] and old == (s, s))
    if c["eligible"] and not extended:
        raise ValueError("lost original eligibility")
    if not extended:
        return p
    d = decide({**c, "eligible": True}, info)["D"]
    if d == f["J"]:
        return p
    p["E"] = d
    if c["eligible"]:
        p["D"] = d
    if quarter:
        if quarter["delta"]["sign"] == -s:
            p["B"] = d
            if quarter["prior"]["sign"] == s:
                p["H"] = d
        elif quarter["delta"]["sign"] == s:
            p["P"] = d
    if month and month["delta"]["sign"] == -s:
        p["R"] = d
    return p


def apply(rows, clock, cal):
    prev = {}
    seq = []
    for w in rows:
        r = clock.get(w["origin"])
        if r:
            q, m = [slope(cal, w["issued_on"], r, n) for n in (3, 1)]
        else:
            q = m = None
        cells = {
            k: project(c, action(c, prev.get(k), r, q, m))
            for k, c in w["cities"].items()
        }
        seq.append({**w, "cities": cells, "quarter": q, "month": m})
        if r:
            prev = {
                k: (c["forecast_sign"]["J"], c["forecast_sign"]["N"])
                for k, c in cells.items()
            }
    return seq


def study(rows, a, b):
    last = {}
    events = []
    tape = []
    spaced = outside = 0
    for i, w in enumerate(rows):
        batch = []
        for k, c in w["cities"].items():
            if c["forecast_sign"][a] == c["forecast_sign"][b]:
                continue
            v = gain(c, a, b)
            events.append((i, k, v))
            batch.append(v)
            if i - last.get(k, -6) >= 6:
                spaced += v
                last[k] = i
            if w["origin"][:4] not in ("2014", "2021"):
                outside += v
        if batch:
            tape.append(
                {
                    "origin": w["origin"],
                    "n": len(batch),
                    "net": sum(batch),
                    "quarter": w["quarter"],
                    "month": w["month"],
                }
            )
    return {
        **spread(events),
        "spaced": spaced,
        "outside": outside,
        "tape": tape,
        "equal_month": mean(v["net"] / v["n"] for v in tape) if tape else None,
    }


def passes(stats, arm, core):
    for base in "JN":
        key = arm + "-" + base
        full = stats["all"]
        if core and (
            full["audit"][key]["omit_year"] <= 0
            or full["audit"][arm + "-J"]["outside"] <= 0
        ):
            return False
        for item in stats.values() if core else [full]:
            v = item["pairs"][key]
            if v["net"] < 0 or v["mae_delta_pp"] > 0:
                return False
            if core and (
                v["net"] == 0
                or v["mae_delta_pp"] == 0
                or any(
                    block[key]["hit_delta_pp"][0] <= 0
                    or block[key]["mae_delta_pp"][1] >= 0
                    for block in item["intervals"].values()
                )
            ):
                return False
    diff = stats["all"]["pairs"]["B-E"]
    return arm == "E" or (diff["net"] > 0 and diff["mae_delta_pp"] <= 0)
