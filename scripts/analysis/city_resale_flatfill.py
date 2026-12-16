"""A separate coverage experiment: never replace an existing directional call."""

from datetime import date
from math import fsum, prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_era import MAIN, PEERS
from .city_reversal_metrics import paired

ARMS = "PABCDU"


def bounds(ticks):
    """Integer numerators over 2000**3, in pessimistic/nominal/optimistic order."""
    if len(ticks) != 3:
        raise ValueError("need three months")
    return tuple(prod(2 * x + h for x in ticks) - 2000**3 for h in (-1, 0, 1))


def cohort(data, members, city):
    rows = [data[k] for k in members if k != city]
    if not rows:
        raise ValueError("empty reference group")
    # Twice the median is exact even for an even number of integer observations.
    return [int(2 * median(column)) for column in zip(*rows, strict=True)]


def agree(a, b):
    return min((a, b), key=abs) if a * b > 0 else 0


def proposals(a, b):
    def certain(x):
        return x[1] if x[0] > 0 or x[2] < 0 else 0

    left, right = certain(a), certain(b)
    p = agree(left, right)
    raw = (p, left, right, agree(a[1], b[1]), -abs(p), abs(p))
    return {k: v / 160_000_000 for k, v in zip(ARMS, raw, strict=True)}


def history(cal, w, lag):
    t = date.fromisoformat(w["origin"])
    m = add_months(t.replace(day=1), -lag)
    at = date.fromisoformat(w["issued_on"])
    months = [add_months(m, i) for i in (-2, -1, 0)]
    if (
        w["reference_month"] != str(m)[:7]
        or at != (t if lag == 2 else cal[m][0])
        or max(q for q, (d, _) in cal.items() if d <= at) != m
        or any(cal[q][0] > at for q in months)
    ):
        raise ValueError("incorrect price clock")
    return months


def predict(calls, cal, groups, months):
    """No outcomes or later months in the decision inputs."""
    output = {}
    evidence = {}
    for city, value in calls.items():
        output[city] = {"L": value, **dict.fromkeys(ARMS, value)}
        if value != 0 or any(cal[q][1][city] != 1000 for q in months):
            continue
        a, b = [cohort(groups, pool, city) for pool in (MAIN, PEERS)]
        output[city].update(proposals(a, b))
        evidence[city] = {"main": a, "peers": b}
    return output, evidence


def replay(rows, cal, lag):
    seq = []
    for w in rows:
        days = history(cal, w, lag)
        calls = {k: c["forecast_pct"]["L"] for k, c in w["cities"].items()}
        groups = {k: bounds([cal[q][1][k] for q in days]) for k in (*MAIN, *PEERS)}
        forecasts, proof = predict(calls, cal, groups, days)
        cells = {}
        for k, f in forecasts.items():
            c = w["cities"][k]
            cells[k] = {
                "city": k,
                "origin": w["origin"],
                "issued_on": w["issued_on"],
                "reference_month": w["reference_month"],
                "forecast_pct": f,
                "forecast_sign": {a: direction(v) for a, v in f.items()},
                "evidence": proof.get(k),
                "observed_sign": c["observed_sign"],
                "observed_pct": c["observed_pct"],
            }
        seq.append(cells)
    return seq


def changed(rows, a):
    cs = [c for c in rows if c["forecast_sign"][a] != c["forecast_sign"]["L"]]
    if any(c["forecast_sign"]["L"] or c["evidence"] is None for c in cs):
        raise ValueError("not a coverage supplement")
    return cs


def outcome(cells, a):
    p = paired(cells, a, "L")
    p["wrong"] = len(cells) - p["gained"]
    p["error_sum_pp"] = fsum(
        abs(c["observed_pct"] - c["forecast_pct"][a]) - abs(c["observed_pct"])
        for c in cells
    )
    return p


def stress(cells, a):
    kept = []
    next_date: dict[str, date] = {}
    losses: dict[date, int] = {}
    for c in cells:
        t = date.fromisoformat(c["origin"])
        city = c["city"]
        if city not in next_date or t >= next_date[city]:
            kept.append(c)
            next_date[city] = add_months(t, 6)
        gain = int(c["forecast_sign"][a] == c["observed_sign"]) - int(
            c["observed_sign"] == 0
        )
        for j in range(1, 7):
            m = add_months(t, j)
            losses[m] = losses.get(m, 0) + gain
    result = outcome(cells, a)
    result["spaced"] = outcome(kept, a)
    result["without_one"] = result["net"] - max([0, *losses.values()])
    return result


def summary(seq):
    cells = [c for group in seq for c in group.values()]
    prior = [c for c in cells if c["forecast_sign"]["L"]]
    if any(c["forecast_pct"][a] != c["forecast_pct"]["L"] for c in prior for a in ARMS):
        raise ValueError("existing forecast changed")
    fills = {a: changed(cells, a) for a in ARMS}
    if fills["P"] != fills["D"] or fills["P"] != fills["U"]:
        raise ValueError("different control coverage")
    return {
        "n": len(cells),
        "scores": {a: scores(cells, a) for a in "L" + ARMS},
        "on_original": scores(prior, "L"),
        "fills": {a: stress(cs, a) for a, cs in fills.items()},
    }


def passes(stats, strict):
    f = stats["fills"]
    p = f["P"]
    ok = p["gained"] > p["wrong"] and p["error_sum_pp"] <= 0
    if strict:
        z = p["spaced"]
        ok &= (
            z["gained"] > z["wrong"]
            and p["without_one"] > 0
            and p["gained"] > max(f[a]["gained"] for a in "DU")
        )
    return ok
