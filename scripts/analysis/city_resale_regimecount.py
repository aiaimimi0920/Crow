"""Compare latent and observed breadth, keeping the same eligible calls."""

from math import prod

import numpy as np

from .city_resale_flatfill import history
from .city_resale_regimefront import slow
from .city_resale_yearmean import update

ARMS = "PABCD"


def tests(strong, ticks):
    rising = sum(x > 1000 for x in ticks)
    return strong, ticks[-1] > 1000, prod(ticks) > 10**9, rising >= 2, rising == 3


def counts(pools, votes, k):
    return [
        [sum(votes[u][i] for u in pool - {k}) for pool in pools]
        for i in range(len(ARMS))
    ]


def replay(g, model, cal, lag):
    pools = [set(g["groups"][p]) for p in ("joint", "market16")]
    if g["groups"] != model["groups"]:
        raise ValueError("different electorates")
    tape = []
    for i, (w, b) in enumerate(zip(g["windows"], model["windows"], strict=True)):
        if any(w[a] != b[a] for a in ("origin", "reference_month", "issued_on")):
            raise ValueError("different model dates")
        months = history(cal, w, lag)
        votes = {}
        if i >= 19:
            for k in pools[0] | pools[1]:
                strong = slow(b["cities"][k]) == 1
                votes[k] = tests(strong, [cal[m][1][k] for m in months])
        cells = {}
        for k, c in w["cities"].items():
            ballot = None
            flags = ""
            if "D" in c["flags"]:
                if i < 19 or c["forecast_sign"]["J"] != 1:
                    raise ValueError("invalid target")
                ballot = counts(pools, votes, k)
                flags = "".join(
                    a for a, n in zip(ARMS, ballot, strict=True) if min(n) >= 3
                )
            if ("P" in c["flags"]) != ("P" in flags and votes[k][0]):
                raise ValueError("parent filter not reproduced")
            cells[k] = {**update(c, flags), "counts": ballot}
        tape.append({**w, "cities": cells})
    return tape


def bounds(rows):
    # A final empty row and column represent abstaining from all switches.
    grid = np.zeros((54, 18), dtype=np.int64)
    for _, _, c in rows:
        x, y = c["counts"][0]
        grid[x, y] -= c["observed_sign"]
    gain = grid[::-1, ::-1].cumsum(0).cumsum(1)[::-1, ::-1]
    return {
        "eligible": len(rows),
        "unfiltered": int(gain[0, 0]),
        "joint_only": int(gain[:, 0].max()),
        "market16_only": int(gain[0].max()),
        "equal": int(gain.diagonal().max()),
        "free": int(gain.max()),
        "fixed": int(gain[3, 3]),
    }


def unique(rows, a, b):
    events: dict[str, dict] = {}
    saved = lost = 0
    for t, k, c in rows:
        if a in c["flags"] and b not in c["flags"]:
            sign = c["observed_sign"]
            events.setdefault(t, {})[k] = -sign
            saved += sign < 0
            lost += sign > 0
    return {"saved": saved, "lost": lost, "origins": events}


def audit(seq, members):
    rows = [
        (w["origin"], k, w["cities"][k])
        for w in seq
        for k in members
        if w["cities"][k]["counts"] is not None
    ]
    rest = [r for r in rows if r[0][:4] not in ("2014", "2021")]
    return {
        "all": bounds(rows),
        "rest": bounds(rest),
        "rest_without_beijing": bounds([r for r in rest if r[1] != "北京"]),
        "exclusive": {
            a + "-" + b: unique(rows, a, b)
            for k in "ABCD"
            for a, b in (("P", k), (k, "P"))
        },
    }
