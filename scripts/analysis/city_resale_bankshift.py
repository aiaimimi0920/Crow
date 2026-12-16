"""Quarter-spaced relative ranks, learned only from mature calls in the other panel."""

from collections import Counter
from datetime import date
from itertools import combinations

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_resale_bankafter import spread
from .city_resale_daycapture import sign
from .city_resale_flatfill import history
from .city_resale_lagfront import ceilings, fit, month, take
from .city_resale_yearmean import update

POOLS = {"joint": "market16", "market16": "donors"}


def rank(windows, i):
    if i < 12:
        return None
    now = windows[i]
    snapshots = []
    for q in range(0, 13, 3):
        w = windows[i - q]
        if month(w) != add_months(month(now), -q) or (
            q and w["issued_on"] >= now["issued_on"]
        ):
            raise ValueError("noncausal reference")
        if "skip" in w["plans"]:
            return None
        snapshots.append(w["plans"])

    def score(tag, field):
        recent, *past = [spread(v[tag][field]) for v in snapshots]
        return sum(sign(recent - x) for x in past)

    return {
        a: [score(tag, a) for tag in ("property", "bank")] for a in ("after", "same")
    }


def point(j, own, position, arm):
    if not j or not position or (arm != "A" and not own):
        return None
    prop, bank = position["same" if arm == "D" else "after"]
    # fit is increasing in x and decreasing in y.
    return (-j * prop if arm != "C" else 0, j * bank if arm != "B" else 0)


def examples(w, keys, arm):
    for k in keys:
        c = w["cities"][k]
        j = c["forecast_sign"]["J"]
        pos = point(j, c["eligible"], w["plans"]["position"], arm)
        if pos is not None:
            yield k, j, pos, -j * c["observed_sign"]


def mature(cal, past, cutoff, at):
    dates = [add_months(month(past), j) for j in range(1, 7)]
    if dates[-1] >= cutoff:
        return False
    if max(cal[d][0] for d in dates) >= at:
        raise ValueError("label not published")
    return True


def replay(g, cal, lag):
    groups = g["groups"]
    counts: dict[str, dict[str, Counter]] = {
        p: {a: Counter() for a in "PABCD"} for p in POOLS
    }
    cursor = 19
    tape: list[dict] = []
    for i, w in enumerate(g["windows"]):
        cutoff = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        while cursor < i and mature(cal, tape[cursor], cutoff, at):
            for p, other in POOLS.items():
                for a, bins in counts[p].items():
                    for _, _, xy, gain in examples(tape[cursor], groups[other], a):
                        bins[xy] += gain
            cursor += 1
        position = rank(g["windows"], i)
        log: dict = {
            "last": tape[cursor - 1]["origin"] if cursor > 19 else None,
            "position": position,
        }
        cells = {}
        for p, other in POOLS.items():
            if set(groups[p]) & set(groups[other]):
                raise ValueError("overlapping donors")
            rules = {a: fit(bins) for a, bins in counts[p].items()}
            log[p] = {a: {"front": f, "net": n} for a, (f, n) in rules.items()}
            for k in groups[p]:
                if k not in w["cities"]:
                    continue
                c = w["cities"][k]
                own = "C" in c["flags"]
                j = c["forecast_sign"]["J"]
                actions = "".join(
                    a
                    for a, (f, n) in rules.items()
                    if take(f, point(j, own, position, a))
                )
                cells[k] = {**update(c, actions), "eligible": own}
        if cells.keys() != w["cities"].keys():
            raise ValueError("incomplete coverage")
        tape.append({**w, "plans": log, "cities": cells})
    return tape


def audit(seq, keys):
    years = [w["origin"][:4] for w in seq]
    pairs = list(combinations(sorted(set(years)), 2))
    out = {}
    for a in "PAD":
        rows = [
            (i, k, j, *xy, z)
            for i, w in enumerate(seq)
            for k, j, xy, z in examples(w, keys, a)
        ]
        keep = np.array(
            [[True] * len(rows)]
            + [[years[r[0]] not in p for r in rows] for p in pairs],
            dtype=bool,
        )
        vals, n = ceilings(rows, keep, True)
        lower = int(vals[1:].argmin())
        out[a] = {
            "eligible": len(rows),
            "net": int(vals[0]),
            "actions": n,
            "after_years": int(vals[1 + lower]),
            "years": pairs[lower],
        }
    return out


def stronger(z):
    scores = z["all"]["scores"]
    return all(scores["P"]["hits"] > scores[a]["hits"] for a in "BCD")
