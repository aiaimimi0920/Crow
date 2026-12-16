"""Apply the fitted regional increment to size alone; no additional direction calls."""

from collections import Counter, defaultdict
from statistics import median

from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_resale_flatfill import history


def limit(j, proposed):
    if not direction(j):
        return j
    v = j * min(1.5, max(0.5, proposed / j))
    return v if direction(v) == direction(j) else j


def ratio(peers, city, h):
    values = [value for k, value in peers.get(h, {}).items() if k != city]
    return median(values) if len(values) >= 4 else 1


def adjust(cs, pool):
    peers: dict[int, dict] = {1: {}, -1: {}}
    for k, c in cs.items():
        if k not in pool or not c["scored"]:
            continue
        f, h = c["forecast_pct"], c["forecast_sign"]["J"]
        if h:
            peers[h][k] = limit(f["J"], f["C"]) / f["J"]
    out = {}
    for k, c in cs.items():
        if k not in pool:
            continue
        old, h = c["forecast_pct"], c["forecast_sign"]["J"]
        f = {a: old[a] for a in "NLJ"}
        j = f["J"]
        if c["scored"] and h:
            p = limit(j, old["C"])
            f.update(
                P=p,
                A=min(p, j, key=abs),
                B=max(p, j, key=abs),
                C=limit(j, old["D"]),
                D=limit(j, j * ratio(peers, k, h)),
            )
        else:
            f.update(dict.fromkeys("PABCD", j))
        if any(direction(f[a]) != h for a in "PABCD"):
            raise ValueError("direction changed by magnitude correction")
        out[k] = {
            **c,
            "before_size": old["C"],
            "forecast_pct": f,
            "forecast_sign": {a: direction(v) for a, v in f.items()},
            "flags": "",
        }
    return out


def replay(g, cal, lag):
    seq = []
    for w in g["windows"]:
        history(cal, w, lag)
        cs = w["cities"]
        cells = {
            k: c
            for pool in ("joint", "market16")
            for k, c in adjust(cs, g["groups"][pool]).items()
        }
        if cells.keys() != cs.keys():
            raise ValueError("unmatched magnitude panel")
        seq.append({**w, "cities": cells})
    return seq


def audit(seq, members, mapping):
    phases = [0.0] * 6
    years: dict[str, float] = defaultdict(float)
    regions: dict[str, float] = defaultdict(float)
    losses: dict[str, float] = defaultdict(float)
    switched: Counter = Counter()
    saved: dict[str, float] = defaultdict(float)
    spaced = 0.0
    earliest: dict[str, int] = {}
    for i, w in enumerate(seq):
        for k in members:
            c = w["cities"][k]
            f = c["forecast_pct"]
            gain = error(c, "J") - error(c, "P")
            phases[i % 6] += gain
            years[w["origin"][:4]] += gain
            regions[mapping[k]] += gain
            losses["right" if hit(c, "J") else "wrong"] -= gain
            if direction(c["before_size"]) != direction(f["J"]):
                tag = (
                    "lost"
                    if hit(c, "J")
                    else "gained"
                    if direction(c["before_size"]) == c["observed_sign"]
                    else "tie"
                )
                switched[tag] += 1
                saved[tag] += abs(c["before_size"] - c["observed_pct"]) - error(c, "P")
            if f["J"] != f["P"] and i >= earliest.get(k, 0):
                earliest[k] = i + 6
                spaced += gain
    return {
        "phase_saved_pp": phases,
        "drop_two_years": sum(sorted([0.0, 0.0, *years.values()])[:-2]),
        "drop_province": sum(regions.values()) - max([0.0, *regions.values()]),
        "spaced": spaced,
        "loss_delta_pp": dict(losses),
        "old_switches": dict(switched),
        "saved_vs_old_pp": dict(saved),
    }


def qualifies(z, stats):
    if any(
        z[t]["scores"]["P"]["mae_pp"] >= z[t]["scores"][r]["mae_pp"]
        for t in ("all", "recent")
        for r in ("J", "D")
    ):
        return False
    return (
        min(
            *stats["phase_saved_pp"],
            stats["drop_two_years"],
            stats["drop_province"],
            stats["spaced"],
            z["pressure"]["P-J"]["also_one_city"][1],
            *(-z["intervals"][b]["P-J"]["mae_delta_pp"][1] for b in (12, 24)),
        )
        > 0
        and stats["loss_delta_pp"].get("wrong", 0) <= 0
    )
