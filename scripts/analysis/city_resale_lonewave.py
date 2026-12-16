"""Test isolated records and bound all two-count monotone decision rules."""

from collections import Counter
from itertools import accumulate

from .city_resale_yearmean import update


def actions(enter, exit_count, record, wave):
    lone = enter == 0 and exit_count > 0
    yes = (
        record and lone,
        record and exit_count > enter,
        record and enter == 0,
        lone,
        wave,
    )
    return "".join(a for a, v in zip("PABCD", yes, strict=True) if v)


def replay(g):
    tape = []
    for w in g["windows"]:
        cells = {}
        for k, c in w["cities"].items():
            flags = ""
            info = c["wave"]
            valid = info is not None and c["side"] == c["forecast_sign"]["J"]
            if valid:
                entered, left = info[0]
                flags = actions(entered, left, "C" in c["flags"], "P" in c["flags"])
            result = update(c, flags)
            if result["forecast_pct"]["D"] != c["forecast_pct"]["P"]:
                raise ValueError("changed wave control")
            cells[k] = {
                **result,
                "counts": info[:2] if valid else None,
                "record": valid and "C" in c["flags"],
            }
        tape.append({**w, "cities": cells})
    return tape


def monotone(points):
    """As entries grow, the selected prefix of exit counts can only grow."""
    xs = sorted({x for x, _ in points})
    ys = sorted({y for _, y in points})
    best = [0] * (1 + len(ys))
    for x in xs:
        previous = accumulate(best, max)
        this_row = accumulate((points.get((x, y), 0) for y in ys), initial=0)
        best = [a + b for a, b in zip(previous, this_row, strict=True)]
    return max(best)


def ceilings(rows, index, require):
    out = {}
    for h, name in [(1, "up"), (-1, "down")]:
        at: Counter = Counter()
        for c in rows:
            if c["forecast_sign"]["J"] == h and (not require or c["record"]):
                at[tuple(c["counts"][index])] -= h * c["observed_sign"]
        out[name] = [
            monotone(at),
            monotone({(y, x): gain for (x, y), gain in at.items()}),
            sum(max(0, v) for v in at.values()),
        ]
    out["both"] = [x + y for x, y in zip(out["up"], out["down"], strict=True)]
    return out


def audit(seq, members):
    available = [
        (w["origin"], k, w["cities"][k])
        for w in seq
        for k in members
        if w["cities"][k]["counts"] is not None
    ]
    rows = [c for _, _, c in available]
    return {
        "events": [
            [t, k, c["forecast_sign"]["J"], c["observed_sign"], c["counts"][0]]
            for t, k, c in available
            if "P" in c["flags"]
        ],
        "limits": {
            name: {tag: ceilings(rows, i, tag == "record") for tag in ("all", "record")}
            for i, name in enumerate(("old", "new"))
        },
    }
