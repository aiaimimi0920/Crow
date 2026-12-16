"""Time a bearish majority from an observed start, not from the panel boundary."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_dissentexit import evaluate_slices
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_tailout import period
from .city_resale_tailturn import POOLS
from .city_resale_tailvote import poll
from .city_resale_yearmean import update


def advance(prev, bearish, month):
    if not bearish:
        return (0, None)
    if prev is None:
        return None
    age, start = prev
    return age + 1, start or month


def choices(age, h):
    down = h == 1 and age <= 3
    up = h == -1 and age > 3
    half = (h == 1) == (age <= 6)
    return (
        ("P" if down or up else "")
        + ("B" if down else "")
        + ("C" if up else "")
        + ("D" if half else "")
    )


def plans(w, pools, state):
    signs = {k: c["forecast_sign"]["J"] for k, c in w["cities"].items()}
    if signs.keys() != set.union(*pools):
        raise ValueError("unbalanced pools")
    moves = {}
    for k, c in w["cities"].items():
        bearish = all(2 * x > n for x, n in (poll(p, signs, k, -1) for p in pools))
        current = state[k] = advance(state.get(k), bearish, w["origin"][:7])
        f = c["forecast_pct"]
        exit_up = f["P"] != f["A"]
        if exit_up and (not bearish or not f["A"] == f["J"] < 0):
            raise ValueError("unexpected prior exit")
        if not current or not current[0]:
            continue
        if exit_up or f["A"] == f["J"] > 0:
            age, start = current
            moves[k] = {"age": age, "start": start, "actions": choices(age, signs[k])}
    return moves


def replay(g, cal, lag):
    pools = [set(g["groups"][k]) for k in POOLS]
    tape, state = [], {}
    for i, w in enumerate(g["windows"]):
        history(cal, w, lag)
        if i and add_months(
            date.fromisoformat(tape[-1]["origin"]), 1
        ) != date.fromisoformat(w["origin"]):
            raise ValueError("missing issue month")
        moves = plans(w, pools, state) if i >= 19 else {}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            info = moves.get(k)
            flags = "PABCD" if f["A"] != f["J"] else ""
            if info:
                flags = info["actions"]
            r = update(c, flags)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("different A")
            cells[k] = dict(r, dissent_age=info)
        tape.append({**w, "cities": cells})
    return tape


def by_event(rows, arm):
    net: Counter[str] = Counter()
    counts: Counter[str] = Counter()
    outside = 0
    for r in rows:
        if arm not in r["actions"]:
            continue
        start = r["start"]
        net[start] += r["net"]
        counts[start] += 1
        if arm != "C" and start[:4] in ("2014", "2021"):
            continue
        if arm != "B" and r["city"] == "北京":
            continue
        outside += r["net"]
    return {
        "counts": dict(counts),
        "net": dict(net),
        "balance": sum((v > 0) - (v < 0) for v in net.values()),
        "outside": outside,
    }


def ceiling(groups):
    """Every age threshold including never correcting a bullish call and the converse."""
    clean = [[r for r in rows if period(r["origin"]) != "overlap"] for rows in groups]
    cuts = {0} | {r["age"] for rows in clean for r in rows}
    best = max(
        min(
            sum(r["net"] for r in rows if (r["h"] == 1) == (r["age"] <= cut))
            for rows in clean
        )
        for cut in cuts
    )
    return {"cuts": len(cuts), "max_worst": best}


def audit(seq, members, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            z = c["dissent_age"]
            if not z:
                continue
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            f, y = c["forecast_pct"]["A"], c["observed_pct"]
            h = c["forecast_sign"]["A"]
            rows.append(
                {
                    **z,
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "city": k,
                    "h": h,
                    "net": -h * c["observed_sign"],
                    "adverse": adverse(ticks, h),
                    "delta": abs(-f / 2 - y) - abs(f - y),
                }
            )
    out = evaluate_slices(seq, members, rows)
    clean = [r for r in rows if period(r["origin"]) != "overlap"]
    for a in "PBCD":
        out[a]["event"] = by_event(rows, a)
        out["clean"][a]["event"] = by_event(clean, a)
    for group in (out, out["clean"]):
        for k in ("net", "n", "adverse"):
            if group["P"][k] != group["B"][k] + group["C"][k]:
                raise ValueError("inconsistent attribution")
    return out
