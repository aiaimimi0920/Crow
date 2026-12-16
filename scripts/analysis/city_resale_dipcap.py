"""Separate fixed reversal decisions from learnable and mechanical amplitude caps."""

from math import fsum
from random import Random

from .city_direction import direction
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls


def decide(f, flip, cap):
    if flip and cap is None:
        raise ValueError("first fall absent from turn ledger")
    if cap is not None and (direction(f) != direction(cap) or abs(cap) > abs(f)):
        raise ValueError("invalid cap")
    if flip:
        return dict.fromkeys("FPHT", -f / 2)
    if cap is None:
        return dict.fromkeys("FPHT", f)
    return {"F": f, "P": cap, "H": f / 2, "T": f / 2 if cap != f else f}


def interval(values):
    rng = Random(20261216)
    n = len(values)
    full, rem = divmod(n, 12)

    def sums(width):
        return [fsum((values + values)[i : i + width]) for i in range(n)]

    blocks, end = sums(12), sums(rem)
    samples = []
    for _ in range(4000):
        batch = [blocks[rng.randrange(n)] for _ in range(full)]
        if rem:
            batch.append(end[rng.randrange(n)])
        samples.append(fsum(batch) / n)
    samples.sort()
    return [samples[99], samples[3899]]


def prepare(tape, keys, span, mirror):
    caps = {
        (r["origin"], r["city"]): (r["R"], r["values"]["C"]) for r in span["ledger"]
    }
    flips = {(r["origin"], r["city"]) for r in mirror["ledger"] if "F" in r["actions"]}
    seq = []
    for t, _, cities in tape:
        batch = {}
        for k in keys:
            v = cities[k]
            f = v["R"]
            base, cap = caps.pop((t, k), (f, None))
            if base != f:
                raise ValueError("changed R")
            q = decide(f, (t, k) in flips, cap)
            if any(
                direction(x) != direction(q["F"])
                or bool(direction(x)) != bool(direction(f))
                for x in q.values()
            ):
                raise ValueError("changed direction")
            batch[k] = {**v, **q}
        seq.append((t, batch))
    if caps:
        raise ValueError("unscored turns")
    return seq


def report(seq, keys, targets, draw):
    n = len(seq) * len(keys)
    cells = [(t, k, v, targets[t, k][0]) for t, batch in seq for k, v in batch.items()]
    scores = {}
    for a in "JARFPHT":
        scores[a] = {
            "hits": sum(direction(v[a]) == direction(y) for t, k, v, y in cells),
            "coverage": sum(bool(direction(v[a])) for t, k, v, y in cells),
            "mae": fsum(abs(v[a] - y) for t, k, v, y in cells) / n,
            "wrong_loss": fsum(
                abs(v[a] - y)
                for t, k, v, y in cells
                if direction(v["R"]) != direction(y)
            ),
        }

    def delta(t, k, a):
        v = book[t][k]
        y = targets[t, k][0]
        return abs(v["P"] - y) - abs(v[a] - y)

    book = dict(seq)
    changes = [delta(t, k, "F") for t, k, v, y in cells if v["P"] != v["F"]]
    series = {
        a: [fsum(delta(t, k, a) for k in keys) / len(keys) for t, _ in seq]
        for a in "FH"
    }
    z = series["F"]
    diff = fsum(changes)
    stats = {
        "actions": len(changes),
        "better": sum(x < 0 for x in changes),
        "worse": sum(x > 0 for x in changes),
        "sum": diff,
        "drop_city": diff
        - min([0] + [fsum(delta(t, k, "F") for t, _ in seq) for k in keys]),
        "drop24": diff
        - min([0] + [fsum(z[i : i + 24]) * len(keys) for i in range(len(z) - 23)]),
        "phases": [fsum(z[i::6]) * len(keys) for i in range(6)],
    }
    if draw:
        stats["bands"] = {a: interval(v) for a, v in series.items()}
    return {"n": n, "scores": scores, "stats": stats}


def passes(q):
    s = q["scores"]
    v = q["stats"]
    return (
        max(v["drop_city"], v["drop24"], *v["phases"]) < 0
        and all(r[1] < 0 for r in v.get("bands", {}).values())
        and all(s["P"]["mae"] < s[a]["mae"] for a in "FHT")
        and s["P"]["wrong_loss"] <= s["F"]["wrong_loss"]
    )


def replay(panel, old, cal, parent, mirror):
    out = {}
    for stage, g in panel.items():
        tape = calls(g, old[stage], stage, cal)
        targets = labels(g["windows"], cal)
        r = out[stage] = {"checks": {"independent": False}}
        for key in GROUPS:
            v = parent[stage][key]
            prior = mirror[stage][key]
            keys = g["groups"][key]
            seq = prepare(tape if key == "primary" else tape[19:], keys, v, prior)
            z = r[key] = {}
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                result = z[tag] = report(batch, keys, targets, tag != "late")
                s = result["scores"]
                for a in "JARF":
                    if a == "F" and tag == "late":
                        continue
                    ref = (prior if a == "F" else v)[tag]["scores"][a]
                    if any(abs(s[a][j] - x) > 1e-10 for j, x in ref.items()):
                        raise ValueError("different comparison")
            r["checks"]["cap_" + key] = all(passes(q) for q in z.values())
            r["checks"]["direction_" + key] = all(
                s["P"]["hits"] > s[a]["hits"]
                and s["P"]["coverage"] >= s[a]["coverage"]
                and s["P"]["mae"] <= s[a]["mae"]
                for s in (z[tag]["scores"] for tag in ("all", "recent"))
                for a in "JR"
            )
    return out
