"""Count same-direction exceptions before projecting the full market onto subgroups."""

from collections import Counter, defaultdict
from statistics import mean

from . import city_resale_breadthscale as prior
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def decide(f, n, state):
    p = dict.fromkeys(ARMS, f["C"])
    p.update(N=f["N"], D=f["D"], A=f["A"])
    if n:
        alternative = -f["A"] / 2
        if n == 1:
            p["Y"] = alternative
            if state != 3:
                p.update(B=alternative, R=f["A"])
            if state == 0:
                p["H"] = alternative
        elif state != 3:
            p["P"] = alternative
    return p


def replay(windows, clock, book, ids, train):
    out = []
    for w in prior.replay(windows, clock, book, ids, train):
        cs = w["cities"]
        counts = Counter(
            c["forecast_sign"]["A"] for c in cs.values() if c["expansion"] == "00"
        )
        cells = {}
        for k, c in cs.items():
            n = 0
            tag = None
            state = None
            side = c["forecast_sign"]["A"]
            if c["expansion"] == "00":
                state = c["profile"][1]
                n = counts[side]
                count = "solo" if n == 1 else "few" if n <= 4 else "many"
                tag = f"{count}:{int(state == 3)}:{side}"
            cells[k] = {
                **project(c, decide(c["forecast_pct"], n, state)),
                "coincidence": tag,
            }
        out.append({"origin": w["origin"], "cities": cells})
    return out


def groups(rows, start="", drop=()):
    by = defaultdict(lambda: defaultdict(list))
    for w in rows:
        t = w["origin"]
        if t < start:
            continue
        for k, c in w["cities"].items():
            if k in drop or not (tag := c.get("coincidence")):
                continue
            p = c["forecast_pct"]
            test = project(c, dict(p, flip=-p["A"] / 2))
            by[tag][t].append(test)
            if c["forecast_sign"]["B"] != c["forecast_sign"]["A"]:
                by["selected"][t].append(test)
    return {
        tag: {
            **paired([c for batch in months.values() for c in batch], "flip", "C"),
            "months": len(months),
            "equal_month": mean(
                paired(cs, "flip", "C")["net"] / len(cs) for cs in months.values()
            ),
        }
        for tag, months in by.items()
    }


def audit(rows):
    baseline = [
        {
            "origin": w["origin"],
            "cities": {
                k: project(c, dict(c["forecast_pct"], D=c["forecast_pct"]["C"]))
                for k, c in w["cities"].items()
            },
        }
        for w in rows
    ]
    return {
        **yearly.audit(rows),
        "over_calibrated": yearly.audit(baseline),
        "groups": groups(rows),
        "late": groups(rows, "2023-09"),
        "outside": groups(rows, drop={"北京", "深圳"}),
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in (stats | transfer).items():
        for period in ("all", "recent"):
            z = g[period]
            diff = z["pairs"]["B-C"]
            checks[name + "_" + period + "_solo"] = (
                diff["net"] > 0 and diff["mae_delta_pp"] <= 0
            )
        z = g["all"]
        a = z["audit"]["over_calibrated"]
        slices = a["slices"]
        checks[name + "_solo_robust"] = (
            a["without_two"] > 0
            and "spaced" in slices
            and slices["spaced"]["B"]["net"] > slices["spaced"]["D"]["net"]
            and all(
                slices[f"phase_{j}"]["B"]["net"] >= slices[f"phase_{j}"]["D"]["net"]
                for j in range(6)
            )
        )
        checks[name + "_solo_interval"] = all(
            z["intervals"][j]["B-C"]["hit_delta_pp"][0] > 0 for j in (12, 24)
        )
    return {}
