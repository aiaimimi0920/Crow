"""Test whether simultaneous resale improvement across sizes confirms a turn."""

from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_twinyear as yearly
from . import city_resale_upturngate as watch
from .city_fold_harness import project
from .city_pmi_once import prices

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def faster(seq):
    if len(seq) != 6:
        raise ValueError("two full quarters required")
    return prod(2 * v - 1 for v in seq[3:]) > prod(2 * v + 1 for v in seq[:3])


def flags(bands, total, new):
    selected = {
        "P": total[-1] > 1000 and faster(total),
        "R": min(total[-1], new) >= 1000,
    }
    if any(None in row for row in bands):
        return selected, "missing"
    small, middle, large = zip(*bands, strict=True)
    improvement = [faster(col) for col in (small, middle, large)]
    current = bands[-1]
    floor = sum(v >= 1000 for v in current) >= 2 and max(current) > 1000
    lift = sum(improvement) >= 2
    broad = (
        all(improvement[1:]) and min(current[1:]) >= 1000 and max(current[1:]) > 1000
    )
    return {
        **selected,
        "B": floor and lift,
        "C": floor,
        "Y": lift,
        "H": broad,
    }, f"{int(floor)}{int(lift)}"


def replay(windows, clock, book, ids, train):
    data, (pair, sizes) = book
    out = []
    for w in watch.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["D"])
            p.update(N=f["N"], A=f["B"])
            tag = None
            if c["confirmation"] == "11":
                total = prices(pair[0], m, k, 6, at)
                new = prices(pair[1], m, k, 1, at)[0]
                bands = [sizes[add_months(m, j)][k] for j in range(-5, 1)]
                actions, tag = flags(bands, total, new)
                p.update({a: f["B"] for a, v in actions.items() if v})
            cells[k] = {**project(c, p), "confirmation": tag}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    return watch.audit(rows)


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]
    results = z["audit"]["signals"]
    core = results["all"]
    delta = z["pairs"]["B-D"]
    checks["breadth_net"] = delta["net"] > 0 and delta["mae_delta_pp"] <= 0
    checks["breadth_selection"] = (
        delta["net"] > Fraction(core["expected"]) and z["pairs"]["B-P"]["net"] > 0
    )
    checks["breadth_stability"] = (
        min(results["outside"]["chosen"]["net"], core["without_half"]) > 0
    )
    return {}
