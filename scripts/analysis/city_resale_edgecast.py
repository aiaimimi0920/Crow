"""Distinguish model switches from unconditional down votes."""

from collections import Counter
from itertools import pairwise

from .city_direction import direction
from .city_resale_dissenttwin import replay as paired
from .city_resale_overlay import LAYERS
from .city_resale_tailout import period, sample
from .city_resale_tailturn import audit
from .city_resale_votetwin import CLOCK
from .city_resale_yearmean import update
from .run_city_cycle_stress import join

PATH = "SV" + LAYERS + "L"


def outside(origin):
    # Half-year targets overlap iff their origin months differ by at most five.
    m = origin[:7]
    return not (
        "2013-08" <= m <= "2015-05"
        or "2020-08" <= m <= "2022-05"
        or period(origin) == "overlap"
    )


def switched(count):
    changed, total = count
    return total >= 4 and 2 * changed > total


def choose(votes, pools, city, h):
    if not h or votes[city] != (h, h):
        return None
    counts = []
    for pool in pools:
        after = [votes[k][1] for k in pool - {city} if votes[k][0] == h]
        counts.append([after.count(-h), len(after)])
    b, c = map(switched, counts)
    d = switched([sum(col) for col in zip(*counts, strict=True)])
    actions = "".join(
        a for a, yes in zip("PBCD", (b and c, b, c, d), strict=True) if yes
    )
    return {"actions": actions, "counts": counts}


def decide(w, twins, pools, ready, rule):
    votes = {
        k: tuple(c["forecast_sign"][a] for a in "TL")
        for k, c in twins["cities"].items()
    }
    cells = {}
    for k, c in w["cities"].items():
        f = c["forecast_pct"]
        active = f["A"] != f["J"]
        info = None
        if ready and not active:
            info = rule(votes, pools, k, direction(f["J"]))
        flags = "PABCD" if active else info["actions"] if info else ""
        r = update(c, flags)
        if r["forecast_pct"]["A"] != f["A"]:
            raise ValueError("unmatched A")
        cells[k] = dict(r, tailturn=info)
    return {**{x: w[x] for x in CLOCK}, "cities": cells, "tail_ready": ready}


def replay(g, twin, lag, cal, rule=choose):
    groups = g["groups"]
    pools = [set(groups[k]) for k in ("donors", "external")]
    if (
        list(map(len, pools)) != [36, 12]
        or len(set.union(*pools)) != 48
        or set.union(*pools) != set(groups["other48"])
        or set.union(*pools, groups["primary"]) != set(groups["joint"])
    ):
        raise ValueError("invalid donor groups")
    pairs = paired(g, twin, lag, cal)
    if len(pairs) != 175:
        raise ValueError("missing issues")
    tape = [
        decide(w, v, pools, i >= 19, rule)
        for i, (w, v) in enumerate(zip(g["windows"], pairs, strict=True))
    ]
    return tape, pairs


def trace(proxy, markets, s, g, pairs):
    main = join(proxy, s)
    cold = markets["market52"]["primary"][s]["windows"]
    rows = []
    for w, v, t, p in zip(main, cold, g["windows"][19:], pairs[19:], strict=True):
        if (
            w["origin"] != t["origin"]
            or any(t[x] != v[x] for x in CLOCK)
            or w["cities"].keys() != v["cities"].keys()
        ):
            raise ValueError("unaligned paths")
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            r = t["cities"][k]
            z = p["cities"][k]
            simple = v["cities"][k]
            if f["N"] != r["forecast_pct"]["N"] or any(
                abs(cell["observed_pct"] - r["observed_pct"]) > 1e-10
                for cell in (c, simple)
            ):
                raise ValueError("different full or simplified anchor")
            if not z["start"] or period(w["origin"]) == "overlap":
                continue
            values = {
                **f,
                "S": z["forecast_pct"]["T"],
                "V": simple["forecast_pct"]["N"],
                "L": z["forecast_pct"]["L"],
            }
            rows.append(
                {
                    "city": k,
                    "origin": w["origin"],
                    "start": z["start"],
                    "truth": r["observed_sign"],
                    "A": r["forecast_sign"]["A"],
                    "bulls": "".join(a for a in PATH if direction(values[a]) > 0),
                }
            )
    return attribution(rows)


def attribution(rows):
    counts: Counter[str] = Counter()
    gains: Counter[str] = Counter()
    final: Counter[str] = Counter()
    net: Counter[str] = Counter()
    missed = []
    for r in rows:
        bull = r["bulls"]
        gain = -r["truth"]
        counts.update(bull)
        for a in bull:
            gains[a] += gain
        if "S" in bull and "L" not in bull:
            last = [b for a, b in pairwise(PATH) if a in bull and b not in bull][-1]
            final[last] += 1
            net[last] += gain
        if "S" in bull and "L" in bull and gain > 0:
            missed.append(r)
    return {
        "n": len(rows),
        "levels": {a: [counts[a], gains[a]] for a in PATH},
        "edges": {
            b: [counts[a] - counts[b], gains[a] - gains[b]] for a, b in pairwise(PATH)
        },
        "last": {a: [final[a], net[a]] for a in PATH if final[a]},
        "missed": missed,
        "ledger": rows,
    }


def study(seq, members, cal):
    result = audit(seq, members, cal)
    result["outside"] = sample(
        [w for w in seq if outside(w["origin"])],
        members,
        [r for r in result["ledger"] if outside(r["origin"])],
    )
    return result
