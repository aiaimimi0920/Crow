"""One nationwide PBC signal, tested separately on two city populations."""

from datetime import date, timedelta
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_credit import signal
from .city_direction import direction
from .city_resale_flatfill import history

ARMS = "PFBCDAX"


def votes(f, b, c):
    if not f * b * c:
        return dict.fromkeys("PFBCD", 0)
    return {
        "P": c if f == b == -c else 0,
        "F": c if f == -c else 0,
        "B": c if b == -c else 0,
        "C": c,
        "D": -f if f == b else 0,
    }


def evidence(panels, issued):
    at = date.fromisoformat(issued)
    cutoff = at - timedelta(days=1)
    info = {k: signal(panel, cutoff) for k, panel in panels.items()}
    m = info["C"]["month"]
    if any(v["month"] != m for v in info.values()):
        raise ValueError("unmatched PBC months")
    fresh = bool(m and m >= str(add_months(at.replace(day=1), -2))[:7])
    pick = votes(*(info[k]["sign"] if fresh else 0 for k in "FBC"))
    return {"month": m, "panels": info, "votes": pick}


def decide(calls, latest, pick):
    majority = direction(sum(direction(x) for x in calls.values()))
    group = [abs(x) for x in calls.values() if direction(x) == majority and majority]
    cutoff = median(group) if group else None
    out = {}
    for k, l in calls.items():
        f = dict.fromkeys(ARMS, l)
        if majority and direction(l) == majority:
            for a, v in pick.items():
                if v == -majority and abs(l) < cutoff:
                    f[a] = -l / 2
            if pick["P"] == -majority:
                f["A"] = -l / 2
                if (latest[k] - 1000) * majority < 0:
                    f["X"] = -l / 2
        out[k] = f
    return out, {"majority": majority, "median": cutoff}


def replay(seq, groups, cal, panels, lag):
    tape = []
    for i, w in enumerate(seq):
        dates = history(cal, w, lag)
        info = evidence(panels[0], w["issued_on"])
        if evidence(panels[1], w["issued_on"])["month"] is not None:
            raise ValueError("review retrieval clock")
        pools = {}
        updates = {}
        if i >= 19:
            for name in ("joint", "market16"):
                calls = {k: w["cities"][k]["forecast_pct"]["L"] for k in groups[name]}
                changes, pools[name] = decide(calls, cal[dates[-1]][1], info["votes"])
                updates.update(changes)
        cities = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            f.update(updates[k] if i >= 19 else dict.fromkeys(ARMS, f["L"]))
            signs = {a: direction(v) for a, v in f.items()}
            if any(bool(signs[a]) != bool(signs["L"]) for a in ARMS):
                raise ValueError("coverage drift")
            cities[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "evidence": info,
                "pools": pools,
                "cities": cities,
            }
        )
    return tape
