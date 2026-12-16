"""Stress the discovery against donor votes, episode dependence and one-off jumps."""

from collections import defaultdict
from datetime import date
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_dipmargin import describe
from .city_resale_dipquant import counts
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_volpresence import qualifies
from .city_resale_volstrata import reassign
from .city_resale_whmix import month

KNOWN = ("2020-12", "2022-12")


def flips(tapes, pools):
    recent = []
    result = {}
    for pair in zip(tapes["initial"], tapes["revision"], strict=True):
        for stage, (t, _, cities) in zip(("initial", "revision"), pair, strict=True):
            recent = [*recent[-2:], {k: direction(v["R"]) for k, v in cities.items()}]
            if len(recent) < 3 or not all(
                set.union(*pools) <= v.keys() for v in recent
            ):
                continue
            a, b, c = recent
            result[stage, t] = [
                {k: c[k] for k in sorted(pool) if a[k] == b[k] == -c[k] != 0}
                for pool in pools
            ]
    return result


def support(net, total):
    return min(net) >= 0 and total > 0


def plan(votes, city, own, expected):
    if votes is None:
        if expected is not None:
            raise ValueError("lost votes")
        return {"actions": "", "changes": [], "self_effect": False}
    if votes[own].get(city) != -1:
        raise ValueError("not a first down")
    remaining = [{k: v for k, v in g.items() if k != city} for g in votes]
    pairs = [
        [sum(v == 1 for v in g.values()), sum(v == -1 for v in g.values())]
        for g in remaining
    ]
    if pairs != expected:
        raise ValueError("mismatched ballots")
    net = [sum(g.values()) for g in remaining]
    total = sum(map(len, remaining))
    act = support(net, total)
    changes = []
    for i, g in enumerate(remaining):
        for k, v in g.items():
            alt = net.copy()
            alt[i] -= v
            if act != support(alt, total - 1):
                changes.append(k)
    with_self = support([sum(g.values()) for g in votes], total + 1)
    flags = (
        ("P" if act else "")
        + ("B" if act and not changes else "")
        + ("C" if net[1 - own] > 0 else "")
        + ("D" if min(net) > 0 else "")
    )
    return {
        "actions": flags,
        "changes": sorted(changes),
        "self_effect": act != with_self,
    }


def stress(cal, city, t):
    m = date.fromisoformat(t).replace(day=1)
    ticks = [cal[add_months(m, i)][1][city] for i in range(1, 7)]
    ticks.remove(max(ticks))
    return {
        "delete": direction(prod(ticks) - 1000**5),
        "both": direction(prod(2 * v - 1 for v in ticks) - 2000**5),
    }


def concentration(rows, calendar, keys):
    active = [r for r in rows if "P" in r["actions"]]
    groups = defaultdict(list)
    for r in active:
        groups[r["origin"]].append(r["net"])
    months = [sum(groups.get(t, [])) for t in calendar]
    net = sum(months)
    drops = {}
    for width in (12, 24):
        best = max(
            [0] + [sum(months[i : i + width]) for i in range(len(months) - width + 1)]
        )
        drops[str(width)] = net - best
    exclude = {}
    for skip in [*KNOWN, "both"]:
        dates = KNOWN if skip == "both" else (skip,)
        exclude[skip] = counts(
            [
                r
                for r in active
                if not any(
                    month(r["origin"], -5) <= t <= month(r["origin"], 5) for t in dates
                )
            ]
        )
    effects = {}
    for k in sorted(keys):
        lost = [r for r in active if k in r["changes"]]
        added = [r for r in rows if "P" not in r["actions"] and k in r["changes"]]
        effects[k] = {
            "lost": counts(lost),
            "added": counts(added),
            "net": net - counts(lost)["net"] + counts(added)["net"],
        }
    mid = len(months) // 2
    return {
        "months": len(groups),
        "equal": mean(mean(v) for v in groups.values()) if groups else None,
        "halves": [sum(months[:mid]), sum(months[mid:])],
        "phases": [sum(months[i::6]) for i in range(6)],
        "drop": drops,
        "exclude": exclude,
        "effects": effects,
        "worst": min(v["net"] for v in effects.values()),
        "stress": {k: sum(r[k] for r in active) for k in ("delete", "both")},
        "self_effect": counts([r for r in rows if r["self_effect"]]),
        "matched": reassign(rows, ("origin",)),
    }


def check(v):
    c = v["concentration"]
    return (
        qualifies(v, "P")
        and v["audit"]["P"]["delta"] <= v["half_delta"]
        and min(
            *c["halves"],
            *c["drop"].values(),
            c["worst"],
            c["stress"]["delete"],
            c["exclude"]["both"]["net"],
            v["audit"]["C"]["net"],
            v["fresh"]["net"],
            v["without_2014"]["net"],
            v["outside"]["net"],
        )
        > 0
    )


def study(stage, g, cal, tape, turns, keys, ref):
    targets = labels(g["windows"], cal)
    out = {"checks": {"independent": False}}
    pooled = []
    for key in GROUPS:
        prior = ref["deeper"][key]
        rows = []
        for r in prior["ledger"]:
            t, k = r["origin"], r["city"]
            decision = plan(
                turns.get((stage, t)), k, int(key == "market16"), r["current"]
            )
            rows.append(
                {
                    **{j: x for j, x in r.items() if j not in ("signals", "actions")},
                    **decision,
                    **stress(cal, k, t),
                }
            )
        pooled.extend(rows)
        z = out[key] = describe(rows, tape[-5][0])
        z["ledger"] = rows
        seq = tape if key == "primary" else tape[19:]
        z["concentration"] = concentration(rows, [w[0] for w in seq], keys)
        if counts([r for r in rows if "P" in r["actions"]]) != prior["active"]:
            raise ValueError("different preannounced control")
        for tag, i in (("all", 0), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= seq[i][0]]
            r = z[tag] = evaluate(seq[i:], g["groups"][key], targets, subset)
            if any(r["scores"][a] != prior[tag]["scores"][a] for a in "JAR"):
                raise ValueError("changed reference scores")
        out["checks"][key] = check(z)
    out["pooled"] = describe(pooled, tape[-5][0])
    out["pooled"]["concentration"] = concentration(pooled, [w[0] for w in tape], keys)
    return out


def replay(panel, old, cal, parent):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    pools = [set(panel["initial"]["groups"][k]) for k in ("joint", "market16")]
    turns = flips(tapes, pools)
    return {
        s: study(s, g, cal, tapes[s], turns, set.union(*pools), parent[s])
        for s, g in panel.items()
    }
