"""Same bearish calls, same peers; swap only the model that identifies a fresh decline."""

from .city_direction import direction
from .city_resale_bearpath import count
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_votetwin import CLOCK
from .city_resale_whmix import month


def actions(before, now):
    t, l, n = [before[j] > 0 > now[j] for j in "TLN"]
    return (
        ("P" if t else "")
        + ("B" if l else "")
        + ("C" if n else "")
        + ("D" if t and l else "")
    )


def aligned(g, twin):
    out = []
    for w, v in zip(g["windows"], twin["windows"], strict=True):
        if any(w[k] != v[k] for k in CLOCK) or w["cities"].keys() != v["cities"].keys():
            raise ValueError("unmatched signatures")
        values = {}
        for k, r in v["cities"].items():
            f = r["forecast_pct"]
            if any(w["cities"][k]["forecast_pct"][j] != f[j] for j in "NL"):
                raise ValueError("unmatched models")
            if k in g["groups"]["market16"] and f["T"] != f["L"]:
                raise ValueError("no paired full version")
            values[k] = {j: direction(f[j]) for j in "TLN"}
        out.append(values)
    return out


def prepare(tape, stage, signs, first):
    prior = {
        (r["origin"], r["city"]): r
        for group in GROUPS
        for name in ("long", "short")
        for r in first[group][name]["ledger"]
        if r["strong"]
    }
    moves = {}
    for i in range(20, len(tape)):
        u, before, old = tape[i - 1]
        t, issued, now = tape[i]
        if before >= issued or month(t, -1) != u[:7]:
            raise ValueError("future predecessor")
        rows = moves[t] = {}
        for k in now:
            r = prior.pop((t, k), None)
            if not r:
                continue
            if (
                r["issued"] != issued
                or not old[k]["R"] > 0 > now[k]["R"]
                or now[k]["R"] != r["forecast"]
            ):
                raise ValueError("changed first decline")
            past, current = signs[i - 1][k], signs[i][k]
            rows[k] = {
                "stage": stage,
                "month": r["month"],
                "before": past,
                "now": current,
                "actions": actions(past, current),
            }
    if prior:
        raise ValueError("unpaired first decline")
    return moves


def assess(seq, keys, targets, rows, baseline):
    old = {(r["origin"], r["city"]) for r in baseline["ledger"]}
    if old != {(r["origin"], r["city"]) for r in rows if "C" in r["actions"]}:
        raise ValueError("changed N transitions")
    out = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        batch = seq[i:]
        part = [r for r in rows if r["origin"] >= batch[0][0]]
        v = out[tag] = evaluate(batch, keys, targets, part)
        prior = baseline[tag]
        if any(v["scores"][a] != prior["scores"][a] for a in "JARC"):
            raise ValueError("different comparison")
        v["previous"] = prior["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["swap"] = {
            key: count(
                [
                    r
                    for r in part
                    if "".join(a for a in "PB" if a in r["actions"]) == key
                ]
            )
            for key in ("PB", "P", "B", "")
        }
        v["outside"] = {
            a: count(
                [
                    r
                    for r in part
                    if a in r["actions"] and not "2013-10" <= r["month"] <= "2014-08"
                ]
            )
            for a in "PBCD"
        }
    return out


def replay(panel, old, cal, parent, twin, first):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves = prepare(tape, s, aligned(g, twin[s]), first[s])
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            z[group] = assess(
                seq,
                keys,
                targets,
                [r for r in rows if r["city"] in keys],
                parent[s][group],
            )
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["other"] = {a: dedup(rows, a) for a in "BCD"}
            z["checks"][group] = passes(q) and q["all"]["outside"]["P"][1] > 0
    return out
