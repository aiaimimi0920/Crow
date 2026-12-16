"""Equalize the number of peer folds and replay without relaxing the amplitude cap."""

from datetime import date
from hashlib import sha256
from math import comb, fsum, isclose

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_dipcap import prepare
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthgap import compare, features, outside, seats
from .city_resale_turnfern import settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def designs(keys):
    if len(set(keys)) != 48 or len(keys) != 48:
        raise ValueError("invalid peer universe")
    out = []
    for i in range(-1, 48):
        order = sorted(keys)
        if i >= 0:
            order.sort(key=lambda k, i=i: sha256(f"{i}:{k}".encode()).digest())
        out.append([order[j::3] for j in range(3)])
    return out


def ballot(k, panels, dist, values):
    counts = []
    for groups in panels:
        yes = 0
        for group in groups:
            if k in group:
                continue
            _, weights = seats({j: dist[j] for j in group})
            m, _, _, stress = compare(k, -1, weights, values)
            yes += int(m < 0 < stress)
        counts.append(yes)
    return counts


def choose(counts, n):
    if len(counts) != 49 or n not in (2, 3) or not all(0 <= v <= n for v in counts):
        raise ValueError("invalid ballot")
    old, *draws = counts
    votes = sum(comb(x, 2) for x in draws)
    total = 48 * comb(n, 2)
    full = draws.count(n)
    flags = "".join(
        a
        for a, test in zip(
            "PBCD",
            (votes * 2 > total, 2 * comb(old, 2) > comb(n, 2), full > 24, old == n),
            strict=True,
        )
        if test
    )
    return votes, total, full, flags


def amount(f, cap):
    if not f <= cap < 0:
        raise ValueError("not a capped negative forecast")
    value = min(-f / 2, -cap)
    if direction(value) != 1:
        raise ValueError("lost coverage")
    return value


def plan(tape, peers, caps, stage):
    panels = designs(peers)
    rows = []
    for (u, before, old), (t, day, cells, ticks) in tape:
        if (
            before >= day
            or month(t, -1) != u[:7]
            or len(cells) != 68
            or old.keys() != cells.keys()
        ):
            raise ValueError("unpaired month")
        if not set(peers) <= ticks.keys():
            continue
        values = {j: features(p, cells[j]["R"]) for j, p in ticks.items()}
        for k in sorted(ticks):
            f = cells[k]["R"]
            if not direction(old[k]["R"]) > 0 > direction(f):
                continue
            dist = {
                j: sum(
                    (x - y) ** 2
                    for x, y in zip(ticks[k][:-3], ticks[j][:-3], strict=True)
                )
                for j in peers
            }
            counts = ballot(k, panels, dist, values)
            yes, total, full, mask = choose(counts, 2 if k in peers else 3)
            cap = caps[t, k]
            overlap = direction(cap) > 0
            rows.append(
                {
                    "city": k,
                    "origin": t,
                    "month": month(t, -2 if stage == "initial" else -1),
                    "stage": stage,
                    "issued": day,
                    "R": f,
                    "h": -1,
                    "cap": cap,
                    "counts": counts,
                    "yes": yes,
                    "total": total,
                    "full": full,
                    "mask": mask,
                    "actions": "" if overlap else mask,
                    "overlap": overlap,
                    "value": cap if overlap else amount(f, cap),
                }
            )
    return rows


def windows(tape, cal, stage):
    for i in range(20, len(tape)):
        t, day, cells = tape[i]
        m = date.fromisoformat(month(t, -2 if stage == "initial" else -1) + "-01")
        ms = [add_months(m, j) for j in range(-38, 1)]
        if ms[0] < min(cal):
            continue
        if any(str(cal[j][0]) > day for j in ms):
            raise ValueError("unpublished prices")
        series = {k: [cal[j][1].get(k) for j in ms] for k in cells}
        yield (
            tape[i - 1],
            (t, day, cells, {k: p for k, p in series.items() if None not in p}),
        )


def report(seq, keys, rows, targets, prior):
    cells = [(v[k], targets[t, k][0]) for t, v in seq for k in keys]
    n = len(cells)
    scores = {}
    for a in ("J", "R", "cap"):
        j = "P" if a == "cap" else a
        scores[a] = {
            "hits": sum(direction(v[j]) == direction(y) for v, y in cells),
            "coverage": sum(bool(direction(v[j])) for v, _ in cells),
            "mae": fsum(abs(v[j] - y) for v, y in cells) / n,
        }
        if scores[a] != prior["scores"][a] or n != prior["n"]:
            raise ValueError("changed denominator or baseline")
    base = scores["cap"]
    alternatives = {}
    for a in "PBCD":
        active = [r for r in rows if a in r["actions"]]
        loss = {
            j: base["mae"] + fsum(r[j] for r in active) / n
            for j in ("raw", "half", "reverse", "delta")
        }
        scores[a] = {
            "hits": base["hits"] + sum(r["net"] for r in active),
            "coverage": base["coverage"],
            "mae": loss.pop("delta"),
        }
        alternatives[a] = loss
    if scores["D"]["hits"] != prior["scores"]["B"]["hits"] or not isclose(
        alternatives["D"]["raw"], prior["scores"]["B"]["mae"], abs_tol=1e-12, rel_tol=0
    ):
        raise ValueError("original partition not reproduced")
    return {"n": n, "scores": scores, "alternatives": alternatives}


def assess(seq, keys, rows, targets, cal, prior):
    def changed(batch, arm):
        return {(r["origin"], r["city"]) for r in batch if arm in r["actions"]}

    if changed(rows, "D") != changed(prior["ledger"], "B"):
        raise ValueError("original actions not reproduced")
    settle(rows, targets, cal)
    for r in rows:
        y = targets[r["origin"], r["city"]][0]
        base = abs(y - r["cap"])
        r.update(
            delta=abs(y - r["value"]) - base,
            half=abs(y + r["value"]) - base,
            reverse=abs(y + r["cap"]) - base,
            raw=abs(y + r["R"] / 2) - base,
        )
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = report(seq[i:], keys, part, targets, prior[tag])
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
    q["other"] = report(
        seq,
        [k for k in keys if k != "北京"],
        [r for r in rows if r["city"] != "北京"],
        targets,
        prior["other"],
    )
    q["outside"] = report(
        [x for x in seq if outside(x[0])],
        keys,
        [r for r in rows if outside(r["origin"])],
        targets,
        prior["outside"],
    )
    return q


def passes(q):
    for tag in ("all", "recent"):
        v = q[tag]["scores"]
        p = v["P"]
        for a in ("J", "R", "cap", "D"):
            if (
                p["hits"] <= v[a]["hits"]
                or p["coverage"] < v[a]["coverage"]
                or p["mae"] > v[a]["mae"]
            ):
                return False
    for tag in ("outside", "other"):
        v = q[tag]["scores"]
        if v["P"]["hits"] <= v["cap"]["hits"]:
            return False
    audit = q["all"]["audit"]["P"]
    return (
        min(
            audit["early"],
            audit["drop_city"],
            audit["drop_six"],
            audit["adverse"],
            q["paired"]["unique"][1],
            q["paired"]["spaced"][1],
        )
        > 0
    )


def replay(panel, old, cal, prior, span, mirror):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        seq = {
            a: prepare(
                tape if a == "primary" else tape[19:],
                g["groups"][a],
                span[s][a],
                mirror[s][a],
            )
            for a in GROUPS
        }
        caps = {
            (t, k): v["P"]
            for batch in seq.values()
            for t, cells in batch
            for k, v in cells.items()
        }
        rows = plan(windows(tape, cal, s), g["groups"]["other48"], caps, s)
        targets = labels(g["windows"], cal)
        for a in GROUPS:
            keys = g["groups"][a]
            z[a] = assess(
                seq[a],
                keys,
                [r for r in rows if r["city"] in keys],
                targets,
                cal,
                prior[s][a],
            )
    for a in GROUPS:
        pair = dedup([r for z in out.values() for r in z[a]["ledger"]], "P")
        for z in out.values():
            z[a]["paired"] = pair
            z["checks"][a] = passes(z[a])
    return out
