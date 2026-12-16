"""Balance first-up and first-down calls without looking past the current edition."""

from math import fsum

from .city_direction import direction
from .city_resale_dipquant import counts
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure, qualifies


def balances(seq, pools, city, width):
    if len(seq) < width + 2:
        return None
    windows = seq[-width - 2 :]
    if any(not (pool - {city}) <= w.keys() for w in windows for pool in pools):
        return None
    out = []
    for pool in pools:
        up = down = 0
        for k in pool - {city}:
            for i in range(width):
                a, b, c = (windows[i + j][k] for j in range(3))
                if a == b and a * c < 0:
                    up += int(c > 0)
                    down += int(c < 0)
        out.append([up, down])
    return out


def actions(current, three):
    if current is None:
        return ""
    delta = sum(u - d for u, d in current)
    return "".join(
        a
        for a, flag in (
            ("P", all(u >= d for u, d in current)),
            ("B", three is not None and all(u >= d for u, d in three)),
            ("C", delta > 0),
            ("D", not any(d for u, d in current)),
        )
        if flag
    )


def switches(tapes, pools):
    recent = []
    last = ""
    states = {}
    for initial, revision in zip(tapes["initial"], tapes["revision"], strict=True):
        if initial[0] != revision[0] or initial[2].keys() != revision[2].keys():
            raise ValueError("unmatched editions")
        for stage, (t, day, cells) in (("initial", initial), ("revision", revision)):
            if day <= last or (stage == "initial" and day != t):
                raise ValueError("out of order")
            last = day
            recent = [*recent[-4:], {k: direction(v["R"]) for k, v in cells.items()}]
            if len(recent) < 3:
                continue
            for k, v in recent[-1].items():
                if v != -1 or not all(q.get(k) == 1 for q in recent[-3:-1]):
                    continue
                current = balances(recent, pools, k, 1)
                three = balances(recent, pools, k, 3)
                states[stage, t, k] = {
                    "current": current,
                    "three": three,
                    "signals": actions(current, three),
                }
    return states


def describe(rows, last):
    selected = [r for r in rows if "P" in r["actions"]]
    return {
        "audit": {a: pressure(rows, a, last) for a in "PBCD"},
        "quiet": counts(
            [r for r in selected if not any(u + d for u, d in r["current"])]
        ),
        "active": counts([r for r in selected if any(u + d for u, d in r["current"])]),
        "fresh": counts([r for r in selected if not r["prior"]]),
        "outside": counts(
            [
                r
                for r in selected
                if r["city"] not in ("北京", "成都", "南昌")
                and r["origin"][:4] != "2019"
                and r["origin"] < last
            ]
        ),
        "without_2014": counts([r for r in selected if r["origin"][:4] != "2014"]),
        "in_2014": {
            a: counts(
                [r for r in rows if a in r["actions"] and r["origin"][:4] == "2014"]
            )
            for a in "PBCD"
        },
        "half_delta": fsum(
            abs(r["actual"] - r["forecast"] / 2) - abs(r["actual"] - r["forecast"])
            for r in selected
        ),
    }


def assess(g, tape, cal, parent, stage, states, one):
    targets = labels(g["windows"], cal)
    result = {}
    pooled = []
    for key in GROUPS:
        ref = parent[key]
        rows = []
        for r in ref["ledger"]:
            tick = r["ticks"][-1]
            if tick >= 1000 or (tick == 999) != one:
                continue
            state = states[stage, r["origin"], r["city"]]
            rows.append({**r, **state, "actions": state["signals"]})
        pooled.extend(rows)
        z = result[key] = describe(rows, tape[-5][0])
        z["ledger"] = rows
        for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            r = z[tag] = evaluate(tape[i:], g["groups"][key], targets, subset)
            if any(r["scores"][a] != ref[tag]["scores"][a] for a in "JAR"):
                raise ValueError("changed reference scores")
    result["pooled"] = describe(pooled, tape[-5][0])
    return result


def replay(panel, old, cal, parent):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    names = panel["initial"]["groups"]
    if names != panel["revision"]["groups"]:
        raise ValueError("changed panels")
    pools = [set(names[k]) for k in ("joint", "market16")]
    states = switches(tapes, pools)
    out = {}
    for s, g in panel.items():
        z = out[s] = {"checks": {"independent": False}}
        for name in ("one", "deeper"):
            z[name] = assess(g, tapes[s], cal, parent[s], s, states, name == "one")
        for key in GROUPS:
            r = z["one"][key]
            z["checks"][key] = (
                qualifies(r, "P")
                and all(r[k]["net"] > 0 for k in ("fresh", "outside", "without_2014"))
                and r["audit"]["P"]["delta"] <= r["half_delta"]
            )
    return out
