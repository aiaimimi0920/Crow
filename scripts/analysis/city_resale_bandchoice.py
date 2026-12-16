"""Only choose between conflicting, previously scored calls on the revision date."""

from collections import defaultdict
from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import month_counts, summarize
from .city_reversal_metrics import paired

CONTROLS = "CMBILTH"
PAIRS = tuple("G-" + k for k in "AN" + CONTROLS) + tuple(k + "-A" for k in CONTROLS)


def conflict(x, y):
    return direction(x.value) * direction(y.value) < 0


def eligible(x, y):
    return conflict(x, y) and x.prob is not None and y.prob is not None


def choose(x, y):
    if not eligible(x, y):
        return dict.fromkeys("G" + CONTROLS, y.value)
    take = {k: x.prob[k] - y.prob[k] > 1e-10 for k in "GCMB"}
    take.update(
        I=True,
        L=abs(x.value) > abs(y.value) + 1e-10,
        T=x.flags["G"] and not y.flags["G"],
        H=take["G"] and take["M"],
    )
    return {k: x.value if v else y.value for k, v in take.items()}


def losses(c):
    values = []
    for call in (c["early"], c["call"]):
        hit = int(direction(call.value) == c["observed_sign"])
        p = call.prob or dict.fromkeys("GCM", 0.5)
        values.extend((p["G"] - hit) ** 2 - (p[k] - hit) ** 2 for k in "CM")
    return [1, *values]


def brier(rows, only):
    days = tuple(w["origin"] for w in rows)
    monthly = np.zeros((len(rows), 5))
    for i, w in enumerate(rows):
        for c in w["cities"].values():
            if not only or eligible(c["early"], c["call"]):
                monthly[i] += losses(c)
    n, *totals = monthly.sum(axis=0)
    result = {
        "n": int(n),
        "delta": [float(v / n) for v in totals] if n else None,
        "ci": {},
    }
    for length in (12, 24):
        draws = month_counts(days, length) @ monthly
        kept = draws[draws[:, 0] > 0]
        result["ci"][length] = {
            "valid": len(kept),
            "bounds": np.quantile(
                kept[:, 1:] / kept[:, :1], [0.025, 0.975], axis=0
            ).T.tolist()
            if len(kept)
            else None,
        }
    return result


def spaced(rows, key):
    kept = []
    due = {}
    for w in rows:
        day = date.fromisoformat(w["origin"])
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f[key] != f["A"] and due.get(k, day) <= day:
                due[k] = add_months(day, 6)
                kept.append(c)
    return paired(kept, key, "A")


def audit(rows):
    groups = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            x, y = c["early"], c["call"]
            if not conflict(x, y):
                continue
            groups["conflict"].append(c)
            if eligible(x, y):
                groups["ready"].append(c)
                groups["G" + str(int(x.flags["G"])) + str(int(y.flags["G"]))].append(c)
                if x.flags["M"] == y.flags["M"]:
                    groups["same_market"].append(c)
                f = c["forecast_sign"]
                if f["G"] != f["C"]:
                    groups["only_G" if f["G"] != f["A"] else "only_C"].append(c)
    return {
        "groups": {
            k: {p: paired(cs, *p.split("-")) for p in ("G-A", "I-A", "G-C", "G-M")}
            for k, cs in groups.items()
        },
        "spaced": spaced(rows, "G"),
        "all_loss": brier(rows, False),
        "ready_loss": brier(rows, True),
    }


def passes(stats, key, controls):
    for period in stats.values():
        sc = period["scores"]
        for k in "AN":
            if (
                sc[key]["hits"] <= sc[k]["hits"]
                or sc[key]["mae_pp"] > sc[k]["mae_pp"] + 1e-10
                or sc[key]["directional_n"] != sc[k]["directional_n"]
            ):
                return False
    full = stats["all"]
    edge = key + "-A"
    return (
        all(full["pairs"][key + "-" + k]["net"] > 0 for k in controls)
        and min(y[edge] for y in full["omit_year"].values()) > 0
        and full["audit"]["spaced"]["net"] > 0
        and all(z[edge]["hit_delta_pp"][0] > 0 for z in full["intervals"].values())
    )


def evaluate(rows):
    out = []
    for w in rows:
        cs = {
            k: project(c, {**c["forecast_pct"], **choose(c["early"], c["call"])})
            for k, c in w["cities"].items()
        }
        out.append({"origin": w["origin"], "cities": cs})
    return {
        tag: {**summarize(seq, PAIRS), "audit": audit(seq)}
        for tag, seq in (("all", out), ("recent", out[-70:]))
    }
