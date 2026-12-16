"""Disentangle model lag from the identity of the cities being scored."""

from collections import Counter, defaultdict
from math import fsum

from .city_direction import direction
from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def poll(w, keys):
    result = []
    for a in "LT":
        counts = Counter(w["cities"][k]["forecast_sign"][a] for k in keys)
        result.append(sum(h for h in (-1, 1) if 2 * counts[h] > len(keys)))
    return result


def held(old, now, strict):
    f, s = old
    if f * s != -1 or (strict and now[0] != now[1]):
        return 0, 0
    return (
        f if now[0] == f and now[1] != s else 0,
        s if now[1] == s and now[0] != f else 0,
    )


def decide(a, l, tick, full, simple):
    if a * l <= 0:
        return ""
    if full * a < 0 and tick * full <= 0:
        return "PB" if full < 0 else "PC"
    return "D" if simple * a < 0 and tick * simple <= 0 else ""


def replay(g, cal, stage, votes, strict):
    keys = set(g["groups"]["joint"])
    tape = []
    prev = None
    for i, w in enumerate(g["windows"]):
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        changes = {}
        board = votes["windows"][i]
        if any(w[k] != board[k] for k in CLOCK):
            raise ValueError("wrong release")
        if i >= 19:
            if prev:
                common = held(poll(prev, keys), poll(board, keys), strict)[0]
                for k, c in w["cities"].items():
                    x = board["cities"][k]
                    y = prev["cities"][k]
                    l = c["forecast_pct"]["L"]
                    t = x["forecast_pct"]["T"]
                    if x["forecast_pct"]["L"] != l or (k not in keys and t != l):
                        raise ValueError("base mismatch")
                    old, now = ([q["full_vote"], q["simple_vote"]] for q in (y, x))
                    f, s = held(old, now, strict)
                    if not (f or s or common):
                        continue
                    a = c["forecast_pct"]["A"]
                    tick = cal[end][1][k] - 1000
                    rows[k] = {
                        "actions": decide(a, l, tick, f, s),
                        "common": common,
                        "full": f,
                        "simple": s,
                        "tick": tick,
                        "T": t,
                        "L": l,
                        "A": a,
                    }
                if common == -1:
                    for k in sorted(keys):
                        old = prev["cities"][k]["forecast_sign"]
                        new = board["cities"][k]["forecast_sign"]
                        if old["T"] > 0 > new["T"]:
                            changes[k] = old["L"]
            prev = board
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "changes": changes,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def parts(rows):
    delta = {}
    for arm in "TLA":
        err = [abs(r[arm] - y) for r, y, h in rows]
        delta[arm] = {
            "hits": sum(direction(r[arm]) == direction(y) for r, y, h in rows),
            "held": sum(r[arm] * h > 0 for r, y, h in rows),
            "mae": fsum(err) / len(rows) if err else None,
            "flip_delta": fsum(
                abs(-r[arm] / 2 - y) - e
                for (r, y, h), e in zip(rows, err, strict=True)
                if r[arm] * h < 0
            ),
        }
    return {
        "n": len(rows),
        "net": sum(direction(y) * h for r, y, h in rows),
        "base": delta,
    }


def paired(tape, members, key):
    groups = defaultdict(list)
    for w in tape:
        for k, r in w["rows"].items():
            h = r[key]
            if k not in members or not h or h * r["tick"] > 0:
                continue
            category = "".join(a for a in "TL" if r[a] * h < 0)
            if category:
                groups[("down" if h < 0 else "up") + "_" + category].append(
                    (r, w["cities"][k]["observed_pct"], h)
                )
    return {name: parts(rows) for name, rows in groups.items()}


def summarize(z, g, tape):
    for tag, q in z["signal"].items():
        ledger = z["audit"][tag]["ledger"]
        for a in "PBCD":
            out = [
                r
                for r in ledger
                if a in r["actions"] and r["origin"][:4] not in ("2014", "2021", "2023")
            ]
            q[a] = outcomes(out)
    z["paired"] = {
        k: {
            mode: paired(tape, set(g["groups"][k]), mode) for mode in ("full", "common")
        }
        for k in ("primary", "joint", "other48", "market16")
    }
    z["turns"] = {}
    for i, w in enumerate(tape):
        if not w["changes"]:
            continue
        r = z["turns"][w["origin"]] = {}
        for k, h in w["changes"].items():
            earlier = g["windows"][i - 1]["cities"][k]
            r[k] = [h, earlier["observed_sign"], w["cities"][k]["observed_sign"]]
