"""Cross-cohort calibration of the six-month magnitude, with a fixed sign."""

from collections import defaultdict
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_identity import histories
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def profile(a, ticks):
    if len(ticks) != 6:
        raise ValueError("two quarters required")
    s = direction(a)
    if not s:
        return None
    band = sum(abs(a) + 1e-12 >= x for x in (0.3, 1, 3))
    state = 2 * int(certain(ticks[:3]) == s) + int(certain(ticks[3:]) == s)
    return band, state


def update(history, cells, ids, allowed):
    batch = defaultdict(list)
    for k, c in cells.items():
        if ids[k] in allowed and c["profile"] is not None:
            b, t = c["profile"]
            value = c["observed_pct"] * c["forecast_sign"]["A"]
            for key in ((b, None), (None, t), (b, t)):
                batch[key].append(value)
    for key, values in batch.items():
        history[key].append(median(values))


def calibrate(a, key, history):
    p = dict.fromkeys(ARMS, a)
    if key is None:
        return p, None
    b, t = key
    broad = history.get((b, None), [])
    fine = history.get(key, [])
    state = history.get((None, t), [])
    n = len(fine)

    def place(arm, magnitude):
        if direction(magnitude) > 0:
            p[arm] = direction(a) * magnitude

    if len(state) >= 36:
        place("Y", median(state))
    if len(broad) >= 36:
        center = median(broad)
        local = median(fine) if n else center
        place("C", center)
        place("P", local if n >= 36 else center)
        place("B", (n * local + 12 * center) / (n + 12))
        p["H"] = (p["B"] + a) / 2
        if t == 3:
            p["R"] = p["B"]
    return p, (len(broad), n, len(state))


def replay(windows, clock, book, ids, train):
    _, (pair, _) = book
    cal = pair[0]
    start = min(cal)
    schedules = [clock[w["origin"]] for w in windows]
    history = {g: defaultdict(list) for g in set(ids.values())}
    result = []
    cursor = 0
    base = union.replay(windows, clock, book, ids, train)
    for w, info, limit in zip(base, schedules, histories(schedules), strict=True):
        while cursor < limit:
            for g, h in history.items():
                update(h, result[cursor]["cities"], ids, train - {g})
            cursor += 1
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            key = None
            if add_months(m, -5) >= start:
                key = profile(a, prices(cal, m, k, 6, info["issued_on"]))
            p, count = calibrate(a, key, history[ids[k]])
            p.update(N=f["N"], D=f["D"])
            cells[k] = {**project(c, p), "profile": key, "training": count}
        result.append({"origin": w["origin"], "cities": cells})
    return result


def detail(rows):
    by = defaultdict(list)
    city = defaultdict(list)
    years = defaultdict(list)
    trace = []
    for w in rows:
        day = w["origin"]
        size = 0
        for k, c in w["cities"].items():
            if c["forecast_sign"]["A"] != c["forecast_sign"]["B"]:
                raise ValueError("calibration changed direction")
            city[k].append(c)
            years[day[:4]].append(c)
            by["right" if hit(c, "A") else "wrong"].append(c)
            if day >= "2023-09":
                by["late"].append(c)
            if c.get("profile") is not None:
                by["state_" + str(c["profile"][1])].append(c)
            if c["forecast_pct"]["B"] != c["forecast_pct"]["A"]:
                size += 1
                by["adjusted"].append(c)
        trace.append(size)

    def contrasts(groups):
        return {k: paired(cs, "B", "A") for k, cs in groups.items()}

    yearly_deltas = contrasts(years)
    kept = sorted(yearly_deltas.values(), key=lambda q: q["n"] * q["mae_delta_pp"])[2:]
    return {
        "by_city": contrasts(city),
        "by_year": yearly_deltas,
        "by_type": contrasts(by),
        "without_two_mae": sum(q["n"] * q["mae_delta_pp"] for q in kept)
        / sum(q["n"] for q in kept),
        "adjustments": trace,
    }


def audit(rows):
    return {**yearly.audit(rows), "range": detail(rows)}


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in (stats | transfer).items():
        checks[name + "_mae"] = all(
            g[period]["pairs"]["B-A"]["mae_delta_pp"] < 0
            for period in ("all", "recent")
        )
    z = stats["joint"]["all"]
    checks["beats_band"] = z["pairs"]["B-C"]["mae_delta_pp"] < 0
    checks["both_signs"] = all(
        z["by_truth"][str(s)]["B-A"]["mae_delta_pp"] <= 0 for s in (-1, 1)
    )
    checks["each_city"] = all(
        v["mae_delta_pp"] <= 0
        for v in stats["primary"]["all"]["audit"]["range"]["by_city"].values()
    )
    checks["without_two_mae"] = z["audit"]["range"]["without_two_mae"] < 0
    checks["range_intervals"] = all(
        z["intervals"][n]["B-A"]["mae_delta_pp"][1] < 0 for n in (12, 24)
    )
    return {}
