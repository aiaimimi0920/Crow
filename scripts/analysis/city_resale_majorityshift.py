"""Falsify the union of early interventions at a peer majority transition."""

from collections import defaultdict

from . import city_resale_dualorigin as union
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_dualvote import snapshot
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def veto(before, after, key, side):
    keys = [u for u in before if u != key]
    n = len(keys)

    def counts(j):
        return [sum(r[u][j] == side for u in keys) for r in (before, after)]

    a, b = counts(0)
    x, y = counts(1)
    opposite = sum(before[u][0] == -side for u in keys)
    flipped = sum(before[u][0] == -side and after[u][0] == side for u in keys)
    return {
        "B": 2 * a <= n < 2 * b,
        "C": 2 * min(opposite, b) > n,
        "Y": 2 * b > n,
        "P": 2 * flipped > n,
        "H": 2 * x <= n < 2 * y,
        "R": 2 * a <= n - 1 < 2 * (b - 1),
    }


def replay(windows, clock, book, ids, train):
    _, (pair, _) = book
    out = []
    prev = {}
    for w in union.replay(windows, clock, book, ids, train):
        t = w["origin"]
        local = snapshot(pair[0], clock[t], ids)
        current = {
            k: (c["forecast_sign"]["N"], local[k][0]) for k, c in w["cities"].items()
        }
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["B"])
            p.update(N=f["N"], D=f["D"])
            if c["source_pair"]:
                stop = veto(prev, current, k, current[k][0])
                p.update({a: f["D"] for a, v in stop.items() if v})
            cells[k] = project(c, p)
        out.append({"origin": t, "cities": cells})
        prev = current
    return out


def audit(rows):
    by = defaultdict(list)
    months = {}
    for w in rows:
        dropped = []
        for c in w["cities"].values():
            if c.get("source_pair"):
                dual = c["source_pair"] == "both"
                if c["forecast_sign"]["B"] != c["forecast_sign"]["A"]:
                    dropped.append(c)
                    by["blocked_both" if dual else "blocked_single"].append(c)
                else:
                    by["kept_both" if dual else "kept_single"].append(c)
        if dropped:
            months[w["origin"]] = paired(dropped, "B", "A")
    return {
        **yearly.audit(rows),
        "removed": months,
        "source_net": {k: paired(v, "A", "D") for k, v in by.items()},
        "marginal": {a: union.stability(rows, a) for a in "DA"},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    return {}


def verify(initial):
    for name, g in (initial["results"] | initial["transfer"]).items():
        z = g["all"]
        diff = z["pairs"]["B-D"]
        checks = initial["checks"]
        checks[name + "_shift_vs_D"] = diff["net"] > 0 and diff["mae_delta_pp"] <= 0
        if name == "joint":
            q = z["pairs"]["B-A"]
            checks["no_main_loss"] = q["net"] >= 0 and q["mae_delta_pp"] <= 0
        if name == "market52":
            checks["transfer_without_best_window"] = (
                z["audit"]["marginal"]["A"]["without_year"] > 0
            )
