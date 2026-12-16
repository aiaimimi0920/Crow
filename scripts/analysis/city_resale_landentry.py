"""Local project disclosures: first eligible issue, six-report absences, paired scores."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_loadbridge import adverse
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize

GROUPS = ("primary", "other48", "market16")


def arrivals(windows, data, delay):
    events = defaultdict(list)
    for name, info in data.items():
        past = {}
        for d, r in sorted(info["reports"].items()):
            published = date.fromisoformat(d)
            cutoff = str(published + timedelta(days=delay))
            w = next((x for x in windows if x["issued_on"] > cutoff), None)
            if w is None:
                continue
            month = published.replace(day=1)
            if month in past:
                raise ValueError("ambiguous month")
            cities = set(r["cities"])
            prior = [add_months(month, -i) for i in range(1, 7)]
            ready = all(t in past for t in prior)
            new = cities.difference(*(past[t] for t in prior)) if ready else set()
            events[w["origin"]].append([name, d, sorted(cities), sorted(new)])
            past[month] = cities
    return dict(events)


def decisions(tape, events):
    recent = []
    moves = {}
    for t, issued, values in tape:
        fresh = defaultdict(list)
        returning = defaultdict(list)
        for tag, d, keys, enter in events.get(t, []):
            if d >= issued:
                raise ValueError("unavailable disclosure")
            for k in keys:
                fresh[k].append(tag)
            for k in enter:
                returning[k].append(tag)
        recent.append(fresh)
        rows = {}
        for k, companies in fresh.items():
            if k not in values or direction(values[k]["R"]) != -1:
                continue
            votes = {j for window in recent[-3:] for j in window.get(k, [])}
            j = direction(values[k]["J"])
            flags = (
                ("P" if returning[k] else "")
                + "B"
                + ("C" if len(votes) > 1 else "")
                + ("D" if returning[k] and j > 0 else "")
            )
            rows[k] = {
                "actions": flags,
                "fresh": sorted(set(companies)),
                "return": sorted(set(returning[k])),
                "j": j,
            }
        if rows:
            moves[t] = rows
    return moves


def matched(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["origin"], r["j"]].append(r)
    counts = Counter({0: 1})
    choices = 0
    for group in groups.values():
        n = sum("P" in r["actions"] for r in group)
        choices += int(0 < n < len(group))
        local = Counter(
            sum(r["net"] for r in subset) for subset in combinations(group, n)
        )
        updated = Counter()
        for v, c in local.items():
            for x, y in counts.items():
                updated[v + x] += c * y
        counts = updated
    return {
        "alternatives": choices,
        "distribution": sorted([k, v] for k, v in counts.items()),
    }


def labels(windows, cal):
    result = {}
    for w in windows:
        t = w["origin"]
        m = date.fromisoformat(t).replace(day=1)
        for k, c in w["cities"].items():
            ticks = [cal[add_months(m, i)][1][k] for i in range(1, 7)]
            y = (prod(ticks) - 10**18) / 10**16
            if abs(c["observed_pct"] - y) > 1e-10:
                raise ValueError("different settlement")
            result[t, k] = y, adverse(ticks, -1)
    return result


def ledger(tape, moves, targets):
    out = []
    for t, issued, cells in tape:
        for k, r in moves.get(t, {}).items():
            y, stress = targets[t, k]
            f = cells[k]["R"]
            out.append(
                {
                    **r,
                    "origin": t,
                    "issued": issued,
                    "city": k,
                    "net": direction(y),
                    "adverse": stress,
                    "delta": abs(y + f / 2) - abs(y - f),
                    "h": -1,
                }
            )
    return out


def evaluate(tape, keys, targets, rows):
    n = len(tape) * len(keys)
    out = {}
    for a in "JAR":
        data = [(cells[k][a], targets[t, k][0]) for t, _, cells in tape for k in keys]
        out[a] = {
            "hits": sum(direction(f) == direction(y) for f, y in data),
            "coverage": sum(bool(direction(f)) for f, y in data),
            "mae": fsum(abs(f - y) for f, y in data) / n,
        }
    for a in "PBCD":
        selected = [r for r in rows if a in r["actions"]]
        out[a] = {
            "hits": out["R"]["hits"] + sum(r["net"] for r in selected),
            "coverage": out["R"]["coverage"],
            "mae": out["R"]["mae"] + fsum(r["delta"] for r in selected) / n,
        }
    return {"n": n, "scores": out}


def study(g, stage, cal, parent, data):
    tape = calls(g, parent, stage, cal)
    targets = labels(g["windows"], cal)
    output = {}
    for delay in (0, 7):
        events = arrivals(g["windows"], data, delay)
        moves = decisions(tape, events)
        for t, _, cells in tape:
            for k in moves.get(t, {}):
                if direction(-cells[k]["R"] / 2) != 1:
                    raise ValueError("lost coverage")
        rows = ledger(tape, moves, targets)
        result = output[str(delay)] = {"events": events, "groups": {}}
        for key in GROUPS:
            names = g["groups"][key]
            seq = tape if key == "primary" else tape[19:]
            selected = [r for r in rows if r["city"] in names]
            recent = [r for r in selected if r["origin"] >= seq[-70][0]]
            r = result["groups"][key] = {
                "ledger": selected,
                "all": evaluate(seq, names, targets, selected),
                "recent": evaluate(seq[-70:], names, targets, recent),
                "audit": {a: summarize(selected, a) for a in "PBCD"},
                "controls": matched(selected),
                "issuer": {
                    j: {
                        a: summarize([x for x in selected if j in x[field]], a)
                        for a, field in (
                            ("P", "return"),
                            ("B", "fresh"),
                            ("D", "return"),
                        )
                    }
                    for j in data
                },
            }
            for tag in ("all", "recent"):
                for a, b in (("R", "B"), ("J", "J"), ("A", "A")):
                    s = r[tag]["scores"][a]
                    old = parent["results"][key][tag]["scores"][b]
                    if (
                        s["hits"] != old["hits"]
                        or s["coverage"] != old["directional_n"]
                        or abs(s["mae"] - old["mae_pp"]) > 1e-9
                    ):
                        raise ValueError("base scores changed")
    output["checks"] = {"independent": False}
    for key in GROUPS:
        main = output["0"]["groups"][key]
        delayed = output["7"]["groups"][key]
        audit = main["audit"]["P"]
        good = (
            min(audit[j] for j in ("adverse", "spaced", "drop_year")) > 0
            and delayed["audit"]["P"]["net"] > 0
        )
        for tag in ("all", "recent"):
            s = main[tag]["scores"]
            for base in ("R", "J"):
                good &= (
                    s["P"]["hits"] > s[base]["hits"]
                    and s["P"]["mae"] <= s[base]["mae"]
                    and s["P"]["coverage"] >= s[base]["coverage"]
                )
        output["checks"][key] = good
    return output
