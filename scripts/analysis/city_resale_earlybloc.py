"""Early alerts from disjoint geographical panels with paired finite-population controls."""

from collections import Counter
from fractions import Fraction
from functools import lru_cache
from math import comb, fsum

from .city_direction import direction
from .city_direction_metrics import error, hit

ARMS = "PJABRFTKD"


@lru_cache(None)
def chance(both, left, right, neither, n):
    """Count ballots with strict majorities for both L<0 and T>0, not independent draws."""
    total = both + left + right + neither
    if min(both, left, right, neither) < 0 or not 1 <= n <= total:
        raise ValueError("invalid paired electorate")
    good = 0
    for i in range(min(both, n) + 1):
        need = max(0, n // 2 + 1 - i)
        for j in range(need, min(left, n - i - need) + 1):
            for k in range(max(need, n - i - j - neither), min(right, n - i - j) + 1):
                good += (
                    comb(both, i)
                    * comb(left, j)
                    * comb(right, k)
                    * comb(neither, n - i - j - k)
                )
    return Fraction(good, comb(total, n))


def actions(l, n, eligible, alarms):
    j, r, f, t, d = (alarms[x] for x in "JrftD")
    out = {}
    for a, on in {
        "P": r or f or t,
        "J": False,
        "A": r or f or t,
        "B": sum((r, f, t)) >= 2,
        "R": f or t,
        "F": r or t,
        "T": r or f,
        "K": t,
        "D": d,
    }.items():
        add = eligible and on and (a == "A" or direction(n) > 0)
        out[a] = -l / 2 if j or add else l
    return out


def replay(g, twin):
    donors = set(g["groups"]["donors"])
    wide = set(g["voters"]["wide"])
    if not wide < donors or len(wide) != 20 or len(donors) != 36:
        raise ValueError("unmatched donor groups")
    tape = []
    for i, (w, old) in enumerate(zip(g["windows"], twin, strict=True)):
        if any(w[k] != old[k] for k in ("origin", "reference_month", "issued_on")):
            raise ValueError("different calendars")
        labels = {}
        if i >= 19:
            for k in donors:
                votes = old["cities"][k]["forecast_sign"]
                labels[k] = (votes["L"] < 0, votes["T"] > 0)
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            if f["L"] != old["cities"][k]["forecast_pct"]["L"]:
                raise ValueError("different city calls")
            alarms = {a: r["forecast_pct"][a] != f["L"] for a in "JrftD"}
            active = r["eligible"]
            if active and (not labels or direction(f["L"]) != 1):
                raise ValueError("invalid expansion")
            opts = actions(f["L"], f["N"], active, alarms)
            prob = None
            if active and not alarms["J"] and f["N"] > 0:
                counts = Counter(labels[j] for j in donors - {k})
                prob = float(
                    chance(
                        counts[True, True],
                        counts[True, False],
                        counts[False, True],
                        counts[False, False],
                        len(wide - {k}),
                    )
                )
                sub = [labels[j] for j in wide - {k}]
                if alarms["t"] != all(
                    2 * sum(col) > len(sub) for col in zip(*sub, strict=True)
                ):
                    raise ValueError("different wide vote")
            f.update(opts)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "probability": prob,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape


def random_panel(rows):
    active = [(c, c["probability"]) for c in rows if c["probability"] is not None]
    gained = fsum(p for c, p in active if c["observed_sign"] < 0)
    lost = fsum(p for c, p in active if hit(c, "L"))
    total = fsum(
        p * (abs(-c["forecast_pct"]["L"] / 2 - c["observed_pct"]) - error(c, "L"))
        for c, p in active
    )
    return {
        "eligible": len(active),
        "gained": gained,
        "lost": lost,
        "net": gained - lost,
        "mae_delta_pp": total / len(rows),
    }


def diff_rows(seq):
    def as_l(c):
        return {
            **c,
            **{a: {**c[a], "L": c[a]["J"]} for a in ("forecast_sign", "forecast_pct")},
        }

    return [{**w, "cities": {k: as_l(c) for k, c in w["cities"].items()}} for w in seq]
