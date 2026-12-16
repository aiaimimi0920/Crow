"""Condition on one target city and integrate over every equal-sized peer draw."""

from collections import Counter
from fractions import Fraction
from functools import lru_cache
from math import comb, fsum

from .city_direction import direction
from .city_direction_metrics import error, hit

ARMS = "PMAB"


@lru_cache(None)
def chance(total, against, take, both=False):
    """If both, a second majority must hold in the complementary set."""
    if not 0 <= against <= total or not 0 < take <= total or (both and take == total):
        raise ValueError("invalid electorate")
    good = 0
    for j in range(max(take // 2 + 1, take + against - total), min(against, take) + 1):
        if not both or 2 * (against - j) > total - take:
            good += comb(against, j) * comb(total - against, take - j)
    return Fraction(good, comb(total, take))


def probabilities(home, remote, h, r):
    if (home, remote) == (51, 16):
        return {
            "local15": chance(51, h, 15) * int(r > 8),
            "split15_36": chance(51, h, 15, True),
            "split35_16": chance(51, h, 35, True),
        }
    if (home, remote) == (15, 52):
        return {"away" + str(n): chance(52, r, n) * int(h > 7) for n in (16, 36)}
    raise ValueError("unexpected markets")


def choose(l, home, away):
    s = direction(l)
    n, m = sum(home.values()) - 1, sum(away.values())
    if not s or not m:
        return dict.fromkeys(ARMS, l), {}
    h, r = home[-s], away[-s]
    a, b = h * 2 > n, r * 2 > m
    p = a and b and home[s] > 1 and away[s] > 0
    f = {
        arm: -l / 2 if ok else l
        for arm, ok in zip(ARMS, (p, a and b, a, b), strict=True)
    }
    return f, {k: float(v) for k, v in probabilities(n, m, h, r).items()}


def replay(g):
    tape = []
    for i, w in enumerate(g["windows"]):
        pools = (
            [g["groups"][k] for k in ("joint", "market16")]
            if i >= 19
            else [g["groups"]["primary"], []]
        )
        calls = {k: r["forecast_pct"]["L"] for k, r in w["cities"].items()}
        counts = [Counter(direction(calls[k]) for k in keys) for keys in pools]
        cells = {}
        for j, keys in enumerate(pools):
            for k in keys:
                r = w["cities"][k]
                l = calls[k]
                actions, pr = choose(l, counts[j], counts[1 - j])
                if actions["M"] != r["forecast_pct"]["M"]:
                    raise ValueError("different majority actions")
                f = {"N": r["forecast_pct"]["N"], "L": l, **actions}
                signs = {a: direction(v) for a, v in f.items()}
                if len(set(map(bool, signs.values()))) != 1:
                    raise ValueError("coverage changed")
                cells[k] = {
                    "forecast_pct": f,
                    "forecast_sign": signs,
                    "probabilities": pr,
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


def expected(rows):
    by: dict[str, list] = {}
    for c in rows:
        l = c["forecast_pct"]["L"]
        delta = abs(-l / 2 - c["observed_pct"]) - error(c, "L")
        for key, p in c["probabilities"].items():
            by.setdefault(key, []).append(
                (p, c["observed_sign"] == -c["forecast_sign"]["L"], hit(c, "L"), delta)
            )
    results = {}
    for k, data in by.items():
        saved = fsum(p for p, good, _, _ in data if good)
        lost = fsum(p for p, _, bad, _ in data if bad)
        results[k] = {
            "gained": saved,
            "lost": lost,
            "net": saved - lost,
            "mae_delta_pp": fsum(p * x for p, _, _, x in data) / len(rows),
        }
    return results
