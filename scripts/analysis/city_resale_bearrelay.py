"""Local price leadership across resale sizes on the first bearish issue of each edition."""

from collections import defaultdict
from math import fsum, prod

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month

KNOWN = ("2021-01", "2021-07", "2022-07", "2020-12", "2022-06", "2022-12", "2026-04")


def quarter(values):
    if None in values:
        return None
    return [prod(values), prod(2 * x - 1 for x in values)]


def strength(levels, k, pools):
    own = levels[k]
    if not own:
        return None
    counts = []
    ok = own[1] > 2000**3
    for pool, minimum in zip(pools, (50, 14), strict=True):
        peers = [levels[j][0] for j in pool if j != k and levels[j]]
        wins = sum(x < own[0] for x in peers)
        counts.append([wins, len(peers)])
        ok &= len(peers) >= minimum and 4 * wins >= 3 * len(peers)
    return [*own, counts, ok]


def decide(q, new_high):
    total, *bands = q
    broad = all(v and v[3] for v in bands)
    rising = all(v and v[1] > 2000**3 for v in bands)
    return (
        ("P" if broad else "")
        + ("B" if total[3] else "")
        + ("C" if rising else "")
        + ("D" if broad and total[1] > new_high else "")
    )


def prepare(tape, g, cal, stage, prior, bands, fresh):
    spans = {
        (r["origin"], r["city"]): r["span"]
        for group in GROUPS
        for r in prior[group]["ledger"]
    }
    pools = [set(g["groups"][j]) for j in ("joint", "market16")]
    members = set.union(*pools)
    out = {}
    for i, (t, day, cells) in enumerate(tape):
        if not i or tape[i - 1][2].keys() != members or cells.keys() != members:
            continue
        before = tape[i - 1][2]
        periods = history(cal, g["windows"][i], 2 if stage == "initial" else 1)
        if any(fresh[j][m]["public_by_day"] > day for m in periods for j in (0, 1)):
            raise ValueError("unavailable price report")
        levels = [{} for _ in range(4)]
        for k in cells:
            j = int(k in pools[1])
            levels[0][k] = quarter([cal[m][1][k] for m in periods])
            for c in range(3):
                levels[c + 1][k] = quarter([bands[j][m][k][c] for m in periods])
        batch = out[t] = {}
        for k, v in cells.items():
            n = spans.get((t, k))
            if not n:
                continue
            prev = before[k]["R"]
            if n == 1 and direction(prev) != 1:
                continue
            if direction(v["R"]) != -1 or (n > 1 and direction(prev) != -1):
                raise ValueError("changed down spell")
            q = [strength(col, k, pools) for col in levels]
            new = [fresh[int(k in pools[1])][m]["ticks"][k][0] for m in periods]
            high = prod(2 * x + 1 for x in new)
            batch[k] = {
                "previous": prev,
                "forecast": v["R"],
                "span": n,
                "series": q,
                "new": prod(new),
                "new_high": high,
                "actions": decide(q, high),
            }
    return out


def matching(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["origin"]].append(r)
    counts = []
    for t, batch in by.items():
        n = sum("P" in r["actions"] for r in batch)
        if n:
            values = sorted([r["net"] for r in batch], reverse=True)
            counts.append(
                [t, n, len(values), sum(values[:n]), n * sum(values) / len(values)]
            )
    return {
        "by_month": counts,
        "best": sum(x[3] for x in counts),
        "expected": fsum(x[4] for x in counts),
    }


def assess(tape, keys, targets, rows, baseline):
    out = {"matched": matching(rows)}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        seq = tape[i:]
        selected = [r for r in rows if r["origin"] >= seq[0][0]]
        q = out[tag] = evaluate(seq, keys, targets, selected)
        if any(q["scores"][a] != baseline[tag]["scores"][a] for a in "JAR"):
            raise ValueError("different comparison")
        q["previous"] = baseline[tag]["previous"]
        q["audit"] = {a: pressure(selected, a, tape[-5][0]) for a in "PBCD"}
        q["eligible"] = len(selected)
        q["without_two"] = pressure(
            [r for r in selected if r["city"] not in ("北京", "武汉")], "P", tape[-5][0]
        )
        q["outside"] = pressure(
            [
                r
                for r in selected
                if not any(
                    month(r["origin"], -5) <= m <= month(r["origin"], 5) for m in KNOWN
                )
            ],
            "P",
            tape[-5][0],
        )
    return out


def qualifies(out):
    q = out["all"]
    p = q["audit"]["P"]
    if (
        min(
            p["adverse"],
            p["drop_city"],
            p["drop_six"],
            p["early"],
            q["without_two"]["net"],
        )
        <= 0
    ):
        return False
    for tag in ("all", "recent"):
        q = out[tag]
        s = q["scores"]
        for base in (s["J"], s["R"], q["previous"]):
            if (
                s["P"]["hits"] <= base["hits"]
                or s["P"]["mae"] > base["mae"]
                or s["P"]["coverage"] < base["coverage"]
            ):
                return False
    return True


def replay(panel, old, cal, parent, bands, fresh):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves = prepare(tape, g, cal, s, parent[s], bands, fresh)
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        result = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            subset = [r for r in rows if r["city"] in keys]
            z = result[group] = {"ledger": subset}
            for name, lo, hi in (
                ("first", 1, 1),
                ("short", 2, 5),
                ("long", 6, len(seq)),
            ):
                z[name] = assess(
                    seq,
                    keys,
                    targets,
                    [r for r in subset if lo <= r["span"] <= hi],
                    parent[s][group],
                )
            result["checks"][group] = qualifies(z["first"])
    return out
