"""Test a prospective exit from the rolling quarter under adverse scenarios."""

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_vetoshare import gain, spread

PAIRS = ("J-N", "B-N", "B-J", "P-J", "R-J", "H-J", "L-J")


def supports(seq, side, robust):
    if side not in (-1, 1):
        raise ValueError("no directional margin")
    value = prod(2 * v - (side if robust else 0) for v in seq)
    return side * (value - 2000 ** len(seq)) > 0


def pressure(ticks, side):
    if len(ticks) != 12:
        raise ValueError("need twelve price months")
    last = ticks[-3:]
    retained = last[1:]

    def qualifies(robust):
        return supports(last, side, robust) and supports(retained, -side, robust)

    plain = qualifies(False)
    robust = qualifies(True)
    scenarios = [supports([*retained, v], -side, True) for v in ticks] if robust else []
    return {
        "P": plain,
        "R": robust,
        "B": sum(scenarios) >= 9,
        "H": robust and scenarios[-1],
        "L": robust and supports(last[-1:], -side, True),
    }


def replay(rows, cal):
    result = []
    prev = {}
    for w in rows:
        day = w["issued_on"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        if result:
            previous = result[-1]
            if (
                previous["issued_on"] >= day
                or str(add_months(m, -1))[:7] != previous["reference_month"]
                or add_months(date.fromisoformat(previous["origin"]), 1).isoformat()
                != w["origin"]
            ):
                raise ValueError("different edition clock")
        ready = add_months(m, -11) >= min(cal)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            s = direction(f["J"])
            eligible = bool(
                ready
                and s
                and k in prev
                and direction(f["N"]) == s == prev[k]["N"] == prev[k]["J"]
            )
            calls = {"N": f["N"], **dict.fromkeys("JBRPHL", f["J"])}
            if eligible:
                flags = pressure(prices(cal, m, k, 12, day), s)
                calls.update({a: -f["J"] / 2 for a, on in flags.items() if on})
            cells[k] = {**project(c, calls), "eligible": eligible}
        result.append({**w, "cities": cells})
        prev = {k: c["forecast_sign"] for k, c in cells.items()}
    return result


def audit(rows, cal):
    events = defaultdict(list)
    for i, w in enumerate(rows):
        later = rows[i + 1] if i + 1 < len(rows) else None
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            for a, b in (("B", "J"), ("B", "N")):
                if f[a] != f[b]:
                    events[a + "-" + b].append((i, k, gain(c, a, b)))
            if not c["eligible"]:
                continue
            side = -f["J"]
            tag = "missing"
            if later:
                m = date.fromisoformat(later["reference_month"] + "-01")
                observed = prices(cal, m, k, 3, later["issued_on"])
                turn = supports(observed, side, False)
                model = later["cities"][k]["forecast_sign"]["N"] == side
                tag = ("price" if turn else "other") + ("_turn" if model else "_stay")
            y = c["observed_sign"]
            v = int(y == side) - int(y == -side)
            for arm in ("pool", "B", "R", "P"):
                if arm == "pool" or f[arm] == side:
                    events[arm + "_" + tag].append((i, k, v))
    return {"steps": {k: spread(v) for k, v in events.items()}}
