"""Keep all bullish calls, not just pairs with opposite realized outcomes."""

from itertools import permutations

import numpy as np

from .city_resale_bankedge import aggregate
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def races(forecasts, votes):
    # First letter is the old rank and second letter is the new rank.
    match = {k: {} for k in forecasts}
    for k, j in permutations(sorted(forecasts), 2):
        old, new = [votes[k][i][1] - votes[j][i][1] for i in range(2)]
        if old and new:
            rank = ("H" if old > 0 else "L") + ("H" if new > 0 else "L")
            match[k][j] = [rank, forecasts[k] < forecasts[j]]
    return match


def decide(peers):
    weak = sum(small for _, small in peers.values())
    change = sum(a == "LH" for a, _ in peers.values())
    counts = [
        sum(a == "LH" and small for a, small in peers.values()),
        change,
        weak,
        sum(a == "HL" and small for a, small in peers.values()),
    ]
    flags = "".join(
        a for a, n in zip("PBCD", counts, strict=True) if n * 2 > len(peers)
    )
    return {"actions": flags, "counts": counts, "n": len(peers)}


def replay(g, intervals):
    tape = []
    for w in g["windows"]:
        q = intervals[w["origin"]]
        forecasts = {
            k: w["cities"][k]["forecast_pct"]["A"]
            for k, h in q["stable"].items()
            if h > 0
        }
        if any(f <= 0 for f in forecasts.values()) or (
            forecasts and q["quotes"]["late"] != w["issued_on"]
        ):
            raise ValueError("unmatched bullish forecast")
        match = races(forecasts, q["quotes"]["votes"] if forecasts else {})
        rows = {k: decide(peers) for k, peers in match.items() if peers}
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "match": match}
        )
    return tape


def outcome(c):
    f, y = c["forecast_pct"]["A"], c["observed_pct"]
    h = c["observed_sign"]
    err = abs(y - f)
    return np.array([int(h < 0), y, err, -h, abs(y + f / 2) - err, f])


def matched(w, small, control, exclude):
    pools = {}
    for k, peers in w["match"].items():
        if k == exclude:
            continue
        for j, (rank, weak) in peers.items():
            if weak == small and rank in ("LH", control) and j != exclude:
                bucket = pools.setdefault(j, {"LH": [], control: []})
                bucket[rank].append(outcome(w["cities"][k]))
    values = [
        np.mean(b["LH"], axis=0) - np.mean(b[control], axis=0)
        for b in pools.values()
        if b["LH"] and b[control]
    ]
    return {
        "n": len(values),
        "mean": np.mean(values, axis=0).tolist() if values else None,
    }


def mechanism(tape):
    out = {}
    for small, side in ((True, "weak"), (False, "rest")):
        for control in ("LL", "HH"):
            full = {w["origin"]: matched(w, small, control, None) for w in tape}
            other = {w["origin"]: matched(w, small, control, "北京") for w in tape}
            exclude = {
                t: v if t[:4] not in ("2017", "2018") else {"n": 0, "mean": None}
                for t, v in full.items()
            }
            out[side + "_" + control] = {
                k: aggregate(by)
                for k, by in (("all", full), ("others", other), ("excluded", exclude))
            }
    return out
