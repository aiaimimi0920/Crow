"""Same-vintage quarterly order recovery and whether the local project adds information."""

from collections import defaultdict
from datetime import date, timedelta
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize


def quarter(series, m, issued, mode):
    keys = [str(add_months(m, -i))[:7] for i in (0, 1, 2, 12, 13, 14)]
    if not set(keys) <= series.keys():
        return None
    days = [series[k][0] for k in keys]
    stamp = date.fromisoformat(max(days)) + timedelta(days=7 if mode == "7" else 0)
    if str(stamp) >= issued:
        return None
    rows = [series[k][1] for k in keys]
    if mode == "clean" and any(any(r["discrepancy"] or []) for r in rows):
        return None
    a, b, c, d = [
        sum(r["sales"][i] for r in batch)
        for batch in (rows[:3], rows[3:])
        for i in (0, 1)
    ]
    return {
        "day": str(stamp),
        "area": [a, c],
        "money": [b, d],
        "both": a > c and b > d,
        "price": b * c > d * a,
    }


def classify(firms, j, local):
    if len(firms) < 2 or not all(v["both"] for v in firms.values()):
        return ""
    return (
        ("P" if j > 0 else "")
        + "B"
        + ("C" if j > 0 and all(v["price"] for v in firms.values()) else "")
        + ("D" if local else "")
    )


def prepare(tape, data, early, poly, official, mode):
    books = {
        j: {r["month"]: (d, r) for d, r in reports["reports"].items()}
        for j, reports in data.items()
        if j != mode
    }
    recent = []
    states = {}
    moves = {}
    for t, issued, cells in tape:
        m = add_months(date.fromisoformat(t).replace(day=1), -1)
        firms = {}
        for name, series in books.items():
            r = quarter(series, m, issued, mode)
            if r:
                firms[name] = r
        fresh = defaultdict(set)
        for tag, d, keys, _ in early.get(t, []) + poly.get(t, []):
            if d >= issued:
                raise ValueError("unavailable local project")
            fresh["ps" if tag == "poly" else tag].update(keys)
        recent.append(fresh)
        cities = {k for w in recent[-3:] for name in firms for k in w[name]}
        stamp = official.get(str(m)[:7])
        status = "missing" if stamp is None else "early" if stamp >= issued else "known"
        states[t] = {
            "firms": firms,
            "official": stamp,
            "status": status,
            "local": sorted(cities),
        }
        for k, f in cells.items():
            if direction(f["R"]) != -1:
                continue
            j = direction(f["J"])
            flags = classify(firms, j, k in cities)
            if flags:
                if direction(-f["R"] / 2) != 1:
                    raise ValueError("lost coverage")
                moves.setdefault(t, {})[k] = {
                    "actions": flags,
                    "j": j,
                    "status": status,
                }
    return states, moves


def timing(rows):
    by_month = defaultdict(list)
    for r in rows:
        by_month[r["origin"]].append(r)
    contrast = []
    for t, batch in by_month.items():
        local = [r for r in batch if "D" in r["actions"]]
        other = [r for r in batch if "D" not in r["actions"]]
        if local and other:
            gap = sum(r["net"] for r in local) - len(local) * sum(
                r["net"] for r in other
            ) / len(other)
            contrast.append([t, len(local), len(other), gap])
    return {"months": contrast, "edge": fsum(v[-1] for v in contrast)}


def assess(seq, names, targets, rows):
    return {
        "all": evaluate(seq, names, targets, rows),
        "recent": evaluate(
            seq[-70:], names, targets, [r for r in rows if r["origin"] >= seq[-70][0]]
        ),
        "ledger": rows,
        "audit": {a: summarize(rows, a) for a in "PBCD"},
        "early": {
            a: summarize([r for r in rows if r["status"] == "early"], a) for a in "PBCD"
        },
        "local_contrast": timing(rows),
    }


def replay(g, stage, cal, base, data, entry, poly, official):
    tape = calls(g, base, stage, cal)
    targets = labels(g["windows"], cal)
    result = {"checks": {"independent": False}}
    for mode in ("0", "7", "clean", "vk", "cm", "ps"):
        delay = "7" if mode == "7" else "0"
        states, moves = prepare(
            tape,
            data,
            entry[delay]["events"],
            poly["public"][delay]["events"],
            official,
            mode,
        )
        rows = ledger(tape, moves, targets)
        out = result[mode] = {"states": states, "groups": {}}
        for key in GROUPS:
            names = g["groups"][key]
            seq = tape if key == "primary" else tape[19:]
            study = out["groups"][key] = assess(
                seq, names, targets, [r for r in rows if r["city"] in names]
            )
            for tag in ("all", "recent"):
                for a in "JAR":
                    if (
                        study[tag]["scores"][a]
                        != entry[delay]["groups"][key][tag]["scores"][a]
                    ):
                        raise ValueError("changed baseline")
    for key in GROUPS:
        main = result["0"]["groups"][key]
        audit = main["audit"]["P"]
        good = min(audit[a] for a in ("adverse", "drop_year", "spaced")) > 0
        for mode in ("clean", "7"):
            good &= result[mode]["groups"][key]["audit"]["P"]["net"] > 0
        for tag in ("all", "recent"):
            scores = main[tag]["scores"]
            for a in "JR":
                good &= (
                    scores["P"]["hits"] > scores[a]["hits"]
                    and scores["P"]["mae"] <= scores[a]["mae"]
                    and scores["P"]["coverage"] >= scores[a]["coverage"]
                )
        result["checks"][key] = good
    return result
