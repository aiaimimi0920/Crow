"""Use disjoint city pools to distinguish broad deceleration from a local pause."""

from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

GROUPS = ("primary", "other48", "market16")


def quarters(ticks, pressure):
    if len(ticks) != 6:
        raise ValueError("two quarters required")
    return (
        prod(2 * v - pressure for v in ticks[:3]) - 2000**3,
        prod(2 * v + pressure for v in ticks[3:]) - 2000**3,
    )


def cuts(values):
    ordered = sorted(values)
    n, rem = divmod(len(ordered), 4)
    if not n or rem:
        raise ValueError("need complete quartiles")
    return [ordered[i - 1] + ordered[i] for i in (n, 2 * n, 3 * n)]


def warns(old, new, h):
    return h * (new - old) < 0 and h * (2 * new - old) < 0


def wave(pairs, h):
    old, new = zip(*pairs, strict=True)
    crossed = [warns(x, y, h) for x, y in zip(cuts(old), cuts(new), strict=True)]
    moving = sum(h * (y - x) < 0 for x, y in pairs)
    majority = 2 * moving > len(pairs)
    return {
        "moving": moving,
        "cuts": crossed,
        "broad": majority and all(crossed),
        "center": majority and crossed[1],
    }


def actions(local, market):
    return "".join(
        a
        for a, yes in (
            ("P", local and market["broad"]),
            ("B", local and market["center"]),
            ("C", market["broad"]),
            ("D", local),
        )
        if yes
    )


def decide(groups, ticks, signs, stress, alternate):
    donors = {
        "primary": "market16" if alternate else "other48",
        "other48": "market16",
        "market16": "other48",
    }
    rows, signals = {}, {}
    for h in (1, -1):
        pairs = {k: quarters(v, h if stress else 0) for k, v in ticks.items()}
        for tag, pool in donors.items():
            members = groups[tag]
            source = groups[pool]
            if not pairs.keys() >= set(members + source):
                continue
            alarm = wave([pairs[k] for k in source], h)
            signals.setdefault(tag, {})[str(h)] = alarm
            for k in members:
                if signs.get(k) != h:
                    continue
                flags = actions(warns(*pairs[k], h), alarm)
                if flags:
                    rows[k] = {"actions": flags}
    return rows, signals


def replay(g, cal, lag, stress=False, alternate=False):
    groups = g["groups"]
    keys = set().union(*(groups[tag] for tag in GROUPS))
    if len(keys) != 68 or [len(groups[tag]) for tag in GROUPS] != [4, 48, 16]:
        raise ValueError("overlapping or incomplete pools")
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, j) for j in range(-5, 1)]
        if any(d in cal and str(cal[d][0]) > w["issued_on"] for d in dates):
            raise ValueError("unavailable price month")
        ticks = {
            k: [cal[d][1][k] for d in dates]
            for k in keys
            if all(d in cal and k in cal[d][1] for d in dates)
        }
        signs = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        rows, signals = decide(groups, ticks, signs, stress, alternate)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "waves": signals,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def matches(tape, members):
    """Diagnostic only. Preserve unpaired decisions in all primary scores."""
    gaps, pairs = [], []
    for w in tape:
        cells = w["cities"]
        picked = {k for k in members if "P" in w["rows"].get(k, {}).get("actions", "")}
        batch = []
        for k in sorted(picked):
            f = cells[k]["forecast_pct"]["A"]
            options = [
                (abs(f - cells[j]["forecast_pct"]["A"]), j)
                for j in members
                if j not in picked and f * cells[j]["forecast_pct"]["A"] > 0
            ]
            if options:
                _, j = min(options)
                a, b = (
                    int(cells[q]["observed_sign"] != cells[q]["forecast_sign"]["A"])
                    for q in (k, j)
                )
                batch.append(a - b)
                pairs.append([w["origin"], k, j, a - b])
        if batch:
            gaps.append(mean(batch))
    return {"pairs": pairs, "months": len(gaps), "gap": mean(gaps) if gaps else None}
