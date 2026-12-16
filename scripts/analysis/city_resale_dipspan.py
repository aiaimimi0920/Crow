"""Duration-stratified first reversals. Learn from settled donor months only."""

from collections import Counter, defaultdict
from datetime import date
from math import fsum, prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls


def streaks(tapes):
    out = {s: {} for s in tapes}
    recent = {}
    last = ""
    for a, b in zip(tapes["initial"], tapes["revision"], strict=True):
        if a[0] != b[0] or not last < a[1] < b[1]:
            raise ValueError("unmatched editions")
        for stage, (t, day, cells) in (("initial", a), ("revision", b)):
            last = day
            new = {}
            for k, v in cells.items():
                h = direction(v["R"])
                prior, length = recent.get(k, (0, 0))
                if h and h == -prior and length >= 2:
                    out[stage][t, k] = (h, length)
                if h:
                    new[k] = (h, 1 + length if h == prior else 1)
            recent = new
    return out


def train(months, t, issued, h, long, targets):
    series = []
    for u, ready, events in months:
        if u >= t or ready > issued:
            continue
        selected = [
            h * targets[u, k][0]
            for k, side, n in events
            if side == h and (long is None or long == (n >= 12))
        ]
        if selected:
            series.append((u, ready, median(selected)))
    return {
        "n": len(series),
        "end": series[-1][0] if series else None,
        "ready": max((q[1] for q in series), default=None),
        "value": median(q[2] for q in series) if len(series) >= 12 else None,
    }


def correct(f, v, mode):
    if v is None or not direction(v):
        return f
    if v < 0:
        return f if mode == "C" else -f / 2
    return f if mode == "B" else direction(f) * min(abs(f), v)


def plan(tape, donors, members, events, cal, targets):
    past = []
    result = []
    for t, issued, cells in tape:
        m = date.fromisoformat(t).replace(day=1)
        ready = str(cal[add_months(m, 6)][0])
        if ready <= issued:
            raise ValueError("non-forward target")
        seen = {}
        for k in members:
            if (t, k) not in events:
                continue
            h, n = events[t, k]
            for tag in (n >= 12, None):
                if (h, tag) not in seen:
                    seen[h, tag] = train(past, t, issued, h, tag, targets)
            q, pooled = seen[h, n >= 12], seen[h, None]
            f = cells[k]["R"]
            values = {
                a: correct(f, (pooled if a == "D" else q)["value"], a) for a in "PBCD"
            }
            if not all(direction(v) for v in values.values()):
                raise ValueError("changed coverage")
            result.append(
                {
                    "origin": t,
                    "issued": issued,
                    "city": k,
                    "h": h,
                    "span": n,
                    "fit": q,
                    "pooled": pooled,
                    "R": f,
                    "values": values,
                }
            )
        batch = [(k, *events[t, k]) for k in donors if (t, k) in events]
        past.append((t, ready, batch))
    return result


def settle(rows, targets, cal):
    for r in rows:
        t, k = r["origin"], r["city"]
        y = targets[t, k][0]
        f = r["R"]
        h = r["h"]
        r["wrong"] = direction(y) != h
        r["delta"] = {a: abs(v - y) - abs(f - y) for a, v in r["values"].items()}
        r["gain"] = {
            a: int(direction(v) == direction(y)) - int(not r["wrong"])
            for a, v in r["values"].items()
        }
        m = date.fromisoformat(t).replace(day=1)
        v = [cal[add_months(m, i)][1][k] for i in range(1, 7)]
        r["adverse"] = (
            -h * direction(prod(2 * x + h for x in v) - 2000**6)
            if direction(r["values"]["P"]) != h
            else 0
        )


def describe(rows):
    return {
        "n": len(rows),
        "fit": sum(r["fit"]["value"] is not None for r in rows),
        "saved": sum(r["gain"]["P"] == 1 for r in rows),
        "lost": sum(r["gain"]["P"] == -1 for r in rows),
        "capped": sum(r["values"]["C"] != r["R"] for r in rows),
        "delta": fsum(r["delta"]["P"] for r in rows),
        "wrong_delta": fsum(r["delta"]["P"] for r in rows if r["wrong"]),
    }


def report(tape, keys, rows, targets):
    base = evaluate(tape, keys, targets, [])
    s = base["scores"]
    n = base["n"]
    for a in "PBCD":
        s[a] = {
            "hits": s["R"]["hits"] + sum(r["gain"][a] for r in rows),
            "coverage": s["R"]["coverage"],
            "mae": s["R"]["mae"] + fsum(r["delta"][a] for r in rows) / n,
        }
    groups = defaultdict(list)
    net = Counter()
    for r in rows:
        key = ("up" if r["h"] == 1 else "down") + (
            "_long" if r["span"] >= 12 else "_short"
        )
        groups[key].append(r)
        net[r["origin"]] += r["gain"]["P"]
    monthly = [net[t] for t, _, _ in tape]
    return {
        **base,
        "summary": describe(rows),
        "strata": {k: describe(v) for k, v in groups.items()},
        "phases": [sum(monthly[i::6]) for i in range(6)],
        "adverse": sum(r["adverse"] for r in rows),
        "drop24": sum(monthly)
        - max([0] + [sum(monthly[i : i + 24]) for i in range(len(tape) - 23)]),
    }


def passes(q):
    s = q["scores"]
    return (
        min(q["adverse"], q["drop24"], *q["phases"]) > 0
        and q["summary"]["wrong_delta"] <= 0
        and all(
            s["P"]["hits"] >= s[a]["hits"] + int(a != "D")
            and s["P"]["mae"] <= s[a]["mae"]
            and s["P"]["coverage"] >= s[a]["coverage"]
            for a in "JRD"
        )
    )


def replay(panel, old, cal, parent):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    turns = streaks(tapes)
    out = {}
    for s, g in panel.items():
        result = out[s] = {"checks": {"independent": False}}
        targets = labels(g["windows"], cal)
        for key in GROUPS:
            tape = tapes[s] if key == "primary" else tapes[s][19:]
            members = g["groups"][key]
            donors = g["groups"]["market16" if key == "other48" else "other48"]
            if set(members) & set(donors):
                raise ValueError("self training")
            rows = plan(tape, donors, members, turns[s], cal, targets)
            settle(rows, targets, cal)
            z = result[key] = {"ledger": rows}
            for tag, seq in (
                ("all", tape),
                ("recent", tape[-70:]),
                ("late", [w for w in tape if w[0] >= "2022-01"]),
            ):
                selected = [r for r in rows if r["origin"] >= seq[0][0]]
                z[tag] = report(seq, members, selected, targets)
                if tag != "late" and any(
                    z[tag]["scores"][a] != parent[s][key][tag]["scores"][a]
                    for a in "JAR"
                ):
                    raise ValueError("changed comparison")
            result["checks"][key] = all(
                passes(z[tag]) for tag in ("all", "recent", "late")
            )
    return out
