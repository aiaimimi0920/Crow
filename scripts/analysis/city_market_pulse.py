"""One independent-basket alert per month, then a group-excluded city decision."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_newhome_turn import conditional, signal
from .city_pmi_once import prices

ARMS = "NBIJWRHDTC"


def unconfirmed(cal: dict, m: date, city: str, day: str) -> int:
    f = signal(cal, m, city, day, 1)
    if not f:
        return 0
    d = direction(f["delta"])
    if abs(f["delta"]) <= 1 or f["change"] * d <= 2:
        return 0
    if d < 0:
        f = signal(cal, m, city, day, -1)
    return d if f["quarter"] <= 0 else 0


def warning(p: int, latest: int, vote: int, ready: bool) -> dict:
    i = latest if ready and p * latest < 0 else 0
    j = vote if ready and p * vote < 0 else 0
    return {"B": i if i == j else 0, "I": i, "J": j}


def pulse(m: date, day: str, new: dict, resale: dict, targets: set) -> dict:
    basket = set(new[m]["ticks"])
    if (
        not basket
        or basket != resale[m]["ticks"].keys()
        or basket & targets
        or (basket | targets) & set(HOLDOUT_CITIES)
    ):
        raise ValueError("invalid signal basket")
    earlier = add_months(m, -3) >= min(resale)
    ready = earlier and add_months(m, -6) >= min(new)
    p = latest = vote = 0
    for k in sorted(basket):
        ticks = prices(resale, m, k, 4 if earlier else 1, day)
        if earlier:
            p += direction(prod(ticks[:-1]) - 1000**3)
        latest += direction(ticks[-1] - 1000)
        if ready:
            vote += unconfirmed(new, m, k, day)
    signs = [direction(v) for v in (p, latest, vote)]
    return {
        "ready": ready,
        "balance": [p, latest, vote],
        "P": signs[0],
        "L": signs[1],
        "V": signs[2],
        "alerts": warning(*signs, ready),
    }


def calls(n: float, major: int, vote: int, alerts: dict) -> dict:
    side = direction(n)
    dissent = side * major < 0
    old = dissent and vote == major
    flip = -n / 2
    b = alerts["B"]
    oppose = b * side < 0
    flags = {a: dissent and major == alerts[a] for a in "BIJ"}
    flags.update(
        W=oppose, R=oppose and major == -b, D=old, T=old and b == major, C=dissent
    )
    return {
        **{a: flip if ok else n for a, ok in flags.items()},
        "N": n,
        "H": n / 2 if flags["B"] else n,
    }


def decisions(cells: dict, groups: dict, votes: dict, alerts: dict) -> tuple:
    if cells.keys() != groups.keys() or cells.keys() != votes.keys():
        raise ValueError("unmatched city mapping")
    totals = Counter()
    for k, v in cells.items():
        totals[groups[k]] += direction(v)
    total = sum(totals.values())
    outside = {g: direction(total - q) for g, q in totals.items()}
    forecasts = {
        k: calls(n, outside[groups[k]], votes[k], alerts) for k, n in cells.items()
    }
    return forecasts, direction(total), outside


def replay(windows, clock, groups, local, other):
    rows, trace = [], []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        day = info["issued_on"]
        z = pulse(m, day, *other, set(groups))
        baseline = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
        votes = {k: unconfirmed(local, m, k, day) for k in groups}
        forecast, market, outside = decisions(baseline, groups, votes, z["alerts"])
        trace.append(
            {
                "origin": t,
                "issued_on": day,
                "reference_month": str(m),
                **z,
                "N": market,
                "outside": outside,
            }
        )
        batch = {}
        for k, c in w["cities"].items():
            f = forecast[k]
            f["U"] = c["forecast_pct"]["U"]
            batch[k] = {
                **c,
                "forecast_pct": f,
                "forecast_sign": {a: direction(q) for a, q in f.items()},
            }
        rows.append({"origin": t, "cities": batch})
    return rows, trace


def score_months(rows: list, trace: list, groups: dict) -> dict:
    """Post-score only. Oracle is never passed to replay."""
    events = []
    bins = []
    totals = Counter()
    for row, z in zip(rows, trace, strict=True):
        if row["origin"] != z["origin"]:
            raise ValueError("unaligned market result")
        cells = row["cities"]
        y = direction(sum(c["observed_sign"] for c in cells.values()))
        p = z["P"]
        turns = y * p < 0
        pred = {"P": p, "N": z["N"], **{a: b or p for a, b in z["alerts"].items()}}
        for a, q in pred.items():
            totals[a + "_hits"] += int(bool(y) and q == y)
            totals[a + "_issued"] += int(bool(q))
        totals["turns"] += turns
        totals["ties"] += y == 0
        totals["prior_ties"] += p == 0
        for a, b in z["alerts"].items():
            totals[a + "_alerts"] += int(bool(b))
            totals[a + "_right"] += int(bool(b) and y == b)
            totals[a + "_wrong"] += int(bool(b) and y == p)
        b = z["alerts"]["B"]
        repeated = bool(b and events and events[-1]["alerts"]["B"] == b)
        totals["repeated"] += repeated
        oracle = 0
        chosen, local = [], []
        for k, c in cells.items():
            f = c["forecast_sign"]
            outcome = c["observed_sign"]
            if turns and z["outside"][groups[k]] == y and f["N"] == -y:
                oracle += outcome * y
            if f["B"] != f["N"]:
                gain = outcome * b
                chosen.append(gain)
                local.append((f["T"] != f["N"], int(gain == 1)))
        if chosen:
            bins.append(local)
        totals["true_turn_net"] += oracle
        totals["true_turn_ceiling"] += max(0, oracle)
        totals["alert_ceiling"] += max(0, sum(chosen))
        totals["alert_net"] += sum(chosen)
        totals["correct_market_net" if turns else "other_market_net"] += sum(chosen)
        events.append(
            {
                **z,
                "truth": y,
                "turn": turns,
                "repeat": repeated,
                "oracle": oracle,
                "changes": len(chosen),
                "net": sum(chosen),
                "local_n": sum(take for take, _ in local),
                "local_net": sum(
                    g for g, (take, _) in zip(chosen, local, strict=True) if take
                ),
            }
        )
    return {
        "totals": dict(totals),
        "months": events,
        "local_selection": conditional(bins),
    }
