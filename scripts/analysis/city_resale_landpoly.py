"""Distinguish a developer's demand signal from the potential new supply."""

from collections import defaultdict
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_landentry import GROUPS, evaluate, labels, study
from .city_resale_loadbridge import adverse
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize


def public(data):
    return {
        "poly": {
            "reports": {
                d: {"cities": sorted(r["open"])}
                for d, r in data["poly"]["reports"].items()
            }
        }
    }


def matches(months):
    entries = []
    for (t, j, h), (selected, others) in months.items():
        if not others or not selected:
            continue
        n, m = len(selected), len(others)
        diff = sum(v > 0 for v in others) / m - sum(v > 0 for v in selected) / n
        edge = -h * (sum(selected) - n * sum(others) / m)
        entries.append([t, j, h, n, m, diff, edge])
    return {
        "strata": entries,
        "matched": sum(r[3] for r in entries),
        "up_gap": fsum(r[3] * r[5] for r in entries),
        "edge": fsum(r[6] for r in entries),
    }


def roll(events):
    return {
        t: {city for _, _, keys, _ in rows for city in keys}
        for t, rows in events.items()
    }


def contrast(seq, keys, events, peers, targets, cal):
    matched = {a: defaultdict(lambda: ([], [])) for a in "PB"}
    rows = []
    for t, issued, cells in seq:
        for k in keys:
            f = cells[k]["R"]
            h = direction(f)
            if not h:
                continue
            arm = "P" if h > 0 else "B"
            j = direction(cells[k]["J"])
            active = k in events.get(t, set())
            y, stress = targets[t, k]
            matched[arm][t, j, h][0 if active else 1].append(direction(y))
            if not active:
                continue
            if direction(-f / 2) != -h:
                raise ValueError("coverage loss")
            if h > 0:
                m = date.fromisoformat(t).replace(day=1)
                stress = adverse([cal[add_months(m, i)][1][k] for i in range(1, 7)], h)
            overlap = k in peers.get(t, set())
            rows.append(
                {
                    "origin": t,
                    "issued": issued,
                    "city": k,
                    "h": h,
                    "j": j,
                    "net": -h * direction(y),
                    "adverse": stress,
                    "delta": abs(y + f / 2) - abs(y - f),
                    "actions": arm
                    + ("C" if overlap and h < 0 and j > 0 else "")
                    + ("D" if overlap and h < 0 else ""),
                }
            )
    return {
        "ledger": rows,
        "all": evaluate(seq, keys, targets, rows),
        "recent": evaluate(
            seq[-70:], keys, targets, [r for r in rows if r["origin"] >= seq[-70][0]]
        ),
        "audit": {a: summarize(rows, a) for a in "PBCD"},
        "matched": {a: matches(matched[a]) for a in "PB"},
    }


def replay(g, stage, cal, parent, data, previous):
    tape = calls(g, parent, stage, cal)
    targets = labels(g["windows"], cal)
    result = {
        name: study(g, stage, cal, parent, source)
        for name, source in (("all", data), ("public", public(data)))
    }
    result["checks"] = {"independent": False}
    for delay in ("0", "7"):
        peers = roll(previous[delay]["events"])
        events = roll(result["public"][delay]["events"])
        arms = result[delay] = {}
        for key in GROUPS:
            seq = tape if key == "primary" else tape[19:]
            r = arms[key] = contrast(seq, g["groups"][key], events, peers, targets, cal)
            for tag in ("all", "recent"):
                baseline = result["public"][delay]["groups"][key][tag]["scores"]["B"]
                if r[tag]["scores"]["B"] != baseline:
                    raise ValueError("different project subset")
    for key in GROUPS:
        main = result["0"][key]
        for a in "PC":
            ok = (
                min(main["audit"][a][k] for k in ("adverse", "spaced", "drop_year")) > 0
            )
            ok &= result["7"][key]["audit"][a]["net"] > 0
            for tag in ("all", "recent"):
                s = main[tag]["scores"]
                for b in "RJ":
                    ok &= (
                        s[a]["hits"] > s[b]["hits"]
                        and s[a]["mae"] <= s[b]["mae"]
                        and s[a]["coverage"] >= s[b]["coverage"]
                    )
            result["checks"][key + "_" + a] = ok
    return result
