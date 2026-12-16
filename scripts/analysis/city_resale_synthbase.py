"""Compare the nearer and remaining peer seats without conditioning on their votes."""

from collections import defaultdict
from math import fsum, lcm
from statistics import fmean

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthfold import amount, designs, passes, windows
from .city_resale_synthgap import compare, features, outside, seats
from .city_resale_turnfern import settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def split(k, groups, ticks):
    folds = []
    for group in groups:
        if k in group:
            continue
        distances = {
            j: sum(
                (x - y) ** 2 for x, y in zip(ticks[k][:-3], ticks[j][:-3], strict=True)
            )
            for j in group
        }
        cut, w = seats(distances)
        folds.append((group, w, list(distances.values()).count(cut)))
    unit = lcm(*(n for _, _, n in folds))
    near, far = {}, {}
    for group, w, n in folds:
        for j in group:
            a = w.get(j, 0) * (unit // n)
            if a:
                near[j] = a
            if a < unit:
                far[j] = unit - a
    if len(folds) not in (2, 3) or (sum(near.values()), sum(far.values())) != (
        6 * len(folds) * unit,
        10 * len(folds) * unit,
    ):
        raise ValueError("incomplete complementary seats")
    return {"near": near, "far": far}


def basket(k, w, ticks, values):
    m, x, _, stress = compare(k, -1, w, values)
    recent = [
        sum(n * (ticks[k][i] - ticks[j][i]) for j, n in w.items()) for i in (-3, -2, -1)
    ]
    return {
        "M": m,
        "x": x,
        "stress": stress,
        "held": recent[2] > 0 and 2 * recent[2] >= sum(recent[:2]),
        "weights": w,
    }


def choose(baskets, votes, old):
    if baskets.keys() != {"near", "far"}:
        raise ValueError("missing comparator")
    if not all(type(v) is bool for v in votes.values()):
        raise ValueError("invalid expansion flag")
    signal = all(z["M"] < 0 < z["stress"] for z in baskets.values())
    state = "missing" if not votes else "expanding" if all(votes.values()) else "other"
    return state, (
        ("P" if signal and state == "expanding" else "")
        + ("B" if signal else "")
        + ("C" if signal and all(z["held"] for z in baskets.values()) else "")
        + ("D" if old else "")
    )


def plan(tape, stage, peers, previous, volumes, cal):
    groups = designs(peers)[0]
    prior = {(r["origin"], r["city"]): r for a in GROUPS for r in previous[a]["ledger"]}
    rows = []
    for (_, _, before), (t, day, cells, ticks) in windows(tape, cal, stage):
        if t > day:
            raise ValueError("turnover not available")
        if not set(peers) <= ticks.keys():
            continue
        values = {j: features(v, cells[j]["R"]) for j, v in ticks.items()}
        for k in sorted(ticks):
            f = cells[k]["R"]
            if not direction(before[k]["R"]) > 0 > direction(f):
                continue
            p = prior.pop((t, k))
            if (p["issued"], p["R"], p["month"], p["stage"]) != (
                day,
                f,
                month(t, -2 if stage == "initial" else -1),
                stage,
            ):
                raise ValueError("different signing clock")
            parts = {
                a: basket(k, w, ticks, values)
                for a, w in split(k, groups, ticks).items()
            }
            votes = volumes[t].get(k, {})
            state, mask = choose(parts, votes, "P" in p["actions"])
            r = {
                j: p[j]
                for j in ("origin", "city", "issued", "stage", "month", "R", "cap", "h")
            }
            overlap = direction(r["cap"]) > 0
            value = r["cap"] if overlap else amount(f, r["cap"])
            if p["value"] != value or overlap != p["overlap"]:
                raise ValueError("different cap")
            r.update(
                overlap=overlap,
                value=value,
                baskets=parts,
                votes=votes,
                state=state,
                mask=mask,
                actions="" if overlap else mask,
            )
            rows.append(r)
    if prior:
        raise ValueError("lost turns")
    return rows


def summarize(rows):
    result = {
        "n": len(rows),
        "net": sum(r["net"] for r in rows),
        "months": len({r["origin"] for r in rows}),
    }
    for a in ("near", "far"):
        tab = defaultdict(list)
        for r in rows:
            b = r["baskets"][a]
            tab[r["origin"]].append(
                [b["M"] - b["U"], b["x"] - r["y"] + b["U"], b["M"] + b["x"] - r["y"]]
            )

        def avg(values):
            return [fmean(v) for v in zip(*values, strict=True)]

        result[a] = {
            "mean": avg([v for batch in tab.values() for v in batch]),
            "monthly": avg([avg(batch) for batch in tab.values()]),
            "over": sum(v[0] > 0 for batch in tab.values() for v in batch),
            "positive_gap": sum(r["y"] > r["baskets"][a]["U"] for r in rows),
        }
    return result


def attribution(rows):
    active = {r["origin"] for r in rows if "D" in r["actions"]}
    shared = active & {r["origin"] for r in rows if "D" not in r["actions"]}
    q = {
        "all": rows,
        "selected": [r for r in rows if "D" in r["actions"]],
        "paired": [r for r in rows if r["origin"] in shared and "D" in r["actions"]],
        "controls": [
            r for r in rows if r["origin"] in shared and "D" not in r["actions"]
        ],
        "elsewhere": [r for r in rows if r["origin"] not in active],
    }
    for state in ("missing", "expanding", "other"):
        part = [r for r in rows if r["state"] == state]
        q[state] = part
        q["B_" + state] = [r for r in part if "B" in r["actions"]]
    return {a: summarize(part) for a, part in q.items()}


def score(part, base, last):
    n = base["n"]
    scores = {a: base["scores"][a] for a in ("J", "R", "cap")}
    cap = scores["cap"]
    audit = {}
    for a in "PBCD":
        z = audit[a] = pressure(part, a, last)
        scores[a] = {
            "hits": cap["hits"] + z["net"],
            "coverage": cap["coverage"],
            "mae": cap["mae"] + fsum(r["delta"] for r in part if a in r["actions"]) / n,
        }
    return {"n": n, "scores": scores, "audit": audit}


def assess(rows, targets, cal, previous, seq):
    settle(rows, targets, cal)
    for r in rows:
        t = r["origin"]
        y = r["y"] = targets[t, r["city"]][0]
        base = abs(r["cap"] - y)
        r.update(delta=abs(y - r["value"]) - base, half=abs(y + r["value"]) - base)
        for b in r["baskets"].values():
            w = b["weights"]
            b["U"] = fsum(v * targets[t, j][0] for j, v in w.items()) / sum(w.values())
    q = {"ledger": rows, "bias": attribution(rows)}
    for tag, test in (
        ("all", lambda r: True),
        ("recent", lambda r: r["origin"] >= seq[-70][0]),
        ("late", lambda r: r["origin"] >= seq[-52][0]),
        ("outside", lambda r: outside(r["origin"])),
        ("other", lambda r: r["city"] != "北京"),
    ):
        q[tag] = score([r for r in rows if test(r)], previous[tag], seq[-5][0])
    return q


def replay(panel, old, cal, prior, volumes):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        rows = plan(tape, s, g["groups"]["other48"], prior[s], volumes, cal)
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}}
        for a in GROUPS:
            part = [r for r in rows if r["city"] in g["groups"][a]]
            q = z[a] = assess(part, targets, cal, prior[s][a], tape)
            for tag in ("all", "recent", "late", "other", "outside"):
                if q[tag]["scores"]["D"] != prior[s][a][tag]["scores"]["P"]:
                    raise ValueError("changed original decisions")
    for a in GROUPS:
        pair = dedup([r for z in out.values() for r in z[a]["ledger"]], "P")
        for z in out.values():
            q = z[a]
            q["paired"] = pair
            z["checks"][a] = passes(q) and all(
                q[tag]["scores"]["P"]["hits"] > q[tag]["scores"]["B"]["hits"]
                and q[tag]["scores"]["P"]["mae"] <= q[tag]["scores"]["B"]["mae"]
                for tag in ("all", "recent")
            )
    return out
