"""One-vintage asking-price spread. Keep scoring of the unseen release separate."""

from datetime import date
from fractions import Fraction
from itertools import combinations
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_offerlead as prior
from .city_fold_harness import project
from .city_resale_stockflow import bounds

ARMS = prior.ARMS
PAIRS = prior.PAIRS
audit = prior.audit
extra_checks = prior.extra_checks


def features(ask, now, outgoing):
    low, high = bounds(ask)
    mom, yoy = now[:2]
    # Compare index levels on the same base of 100.
    lower = Fraction(100 * (2 * yoy - 1), 2 * outgoing + 1)
    upper = Fraction(100 * (2 * yoy + 1), 2 * outgoing - 1)
    return {
        "spread": (100 + low - upper, 100 + high - lower),
        "raw": (
            100 + low - Fraction(2 * yoy + 1, 20),
            100 + high - Fraction(2 * yoy - 1, 20),
        ),
        "momentum": (mom, mom),
        "base": Fraction(100 * yoy, outgoing),
    }


def signals(cal, r, table):
    origin = r["origin"]
    t = date.fromisoformat(r["observation_month"] + "-01")
    a, b = cal[add_months(t, -1)], cal[add_months(t, -12)]
    if (
        str(add_months(t, 1).replace(day=12)) != origin
        or max(a["public_by_day"], b["public_by_day"], r["public_by"]) >= origin
    ):
        raise ValueError("unavailable price input")
    return {
        k: features(row[2], a["ticks"][k], b["ticks"][k][0]) for k, row in table.items()
    }


def leaders(rows):
    if len(rows) != 44:
        raise ValueError("unbalanced price panel")
    return {
        k: tuple(
            sum(f[m][0] > v[m][1] for v in rows.values()) >= 33
            for m in ("spread", "raw", "momentum")
        )
        + (f["spread"][0] > 0,)
        for k, f in rows.items()
    }


def ordered(a, b):
    return int(a[0] > b[1]) - int(b[0] > a[1])


def diagnostic(rows, actual):
    counts = {m: [0, 0] for m in ("spread", "raw", "momentum", "residual", "against")}

    def record(metric, side, delta):
        if side and delta:
            counts[metric][int(side * delta < 0)] += 1

    for i, j in combinations(rows, 2):
        a, b = rows[i], rows[j]
        u, v = actual[i], actual[j]
        diff = u[0] - v[0]
        side = ordered(a["spread"], b["spread"])
        for m in ("spread", "raw", "momentum"):
            record(m, ordered(a[m], b[m]), diff)
        record("residual", side, Fraction(u[1] - v[1], 10) - a["base"] + b["base"])
        if side * ordered(a["momentum"], b["momentum"]) <= 0:
            record("against", side, diff)
    return counts


def mechanism(panels, cal):
    months = {}
    for t, rows in panels.items():
        next_release = cal[add_months(date.fromisoformat(t[:7] + "-01"), -1)]
        if next_release["public_by_day"] <= t:
            raise ValueError("not a future release")
        scores = diagnostic(rows, next_release["ticks"])
        outside = {k: v for k, v in rows.items() if k not in ("北京", "深圳")}
        scores["outside"] = diagnostic(outside, next_release["ticks"])["spread"]
        months[t] = {"released": next_release["public_by_day"], "pairs": scores}
    metrics = {}
    for metric in ("spread", "raw", "momentum", "residual", "against", "outside"):
        vals = [
            Fraction(a - b, a + b)
            for m in months.values()
            for a, b in [m["pairs"][metric]]
            if a + b
        ]
        metrics[metric] = {
            "months": len(vals),
            "mean": float(mean(vals)) if vals else None,
            "without_best": float((sum(vals) - max(vals)) / (len(vals) - 1))
            if len(vals) > 1
            else None,
        }
    good = all(
        metrics[k]["months"] == len(months) > 1
        for k in ("spread", "raw", "momentum", "outside")
    )
    return {
        "periods": months,
        "metrics": metrics,
        "passed": good
        and metrics["spread"]["mean"]
        > max(0, metrics["raw"]["mean"], metrics["momentum"]["mean"])
        and min(metrics["outside"]["mean"], metrics["spread"]["without_best"]) > 0,
    }


def revised(f, flags, eligible):
    a = f["B"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if flags and a < 0:
        if flags[0]:
            p["C"] = -a / 2
        if eligible:
            for m, yes in zip("BYPH", flags, strict=True):
                if yes:
                    p[m] = -a / 2
            if flags[0]:
                p["R"] = a / 2
    return p


def replay(windows, clock, book, ids, train):
    data, (base, offers) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        values = offers.get(t, {})
        selected = prior.watch(w["cities"], base[0][0], clock[t]) if values else set()
        cells = {}
        for k, c in w["cities"].items():
            eligible = k in values and k in selected
            p = revised(c["forecast_pct"], values.get(k), eligible)
            cells[k] = {
                **project(c, p),
                "covered": k in values,
                "watch": eligible,
                "late_prior": False,
            }
        out.append({"origin": t, "cities": cells})
    return out
