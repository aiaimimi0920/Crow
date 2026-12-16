"""Test a mortgage turning point both with and without the sector disclosure clock."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_labor import assess, qualify
from .city_resale_landentry import GROUPS, labels
from .city_resale_mortgagecost import snapshot
from .city_resale_sectorwatch import CLOCKS, diagnostics, plan
from .city_resale_streakjoint import calls
from .city_resale_synthrate import capped
from .city_resale_turnfern import settle


def rates(cal, t, issued):
    last = snapshot(cal, t, issued, "strict")
    if not last or not last["prior"]:
        return None
    q = last["quarter"]
    m = date(int(q[:4]), int(q[-1]) * 3, 1)
    oldest = cal.get(add_months(m, -6))
    if not oldest or oldest["strict"] >= issued:
        return None
    mid = last["prior"]
    return {
        "quarters": [oldest["quarter"], mid["quarter"], q],
        "by": max(last["by"], mid["by"], oldest["strict"]),
        "diff": [mid["bp"] - oldest["bp"], last["bp"] - mid["bp"]],
    }


def mask(alert, info):
    up = bool(info and info["diff"][1] > 1)
    turn = up and info["diff"][0] <= 1
    return (
        ("P" if alert and turn else "")
        + ("B" if alert and up else "")
        + ("C" if turn else "")
        + ("D" if alert else "")
    )


def overlay(times, rows, curve):
    for t, v in times.items():
        v["rate"] = curve[t]
        v["actions"] = mask("P" in v["actions"], curve[t])
    for r in rows:
        r["actions"] = times[r["origin"]]["actions"]


def stress(times, q):
    reports = Counter()
    visible = set()
    for t, (n, gain) in q["alerts"].items():
        if n:
            chain = times[t]["rate"]["quarters"]
            visible.add(chain[-1])
            for name in chain:
                reports[name] += gain
    return {
        "by_report": dict(reports),
        "distinct": len(visible),
        "drop": q["timing"]["P"]["net"] - max([0, *reports.values()]),
    }


def counterfactual(curve, keys, caps, targets):
    periods = {}
    for t, v in curve.items():
        if "C" not in mask(False, v):
            continue
        current = v["quarters"][-1]
        moves = [
            -direction(targets[t, k][0]) for k in keys if direction(caps[t, k]) > 0
        ]
        periods.setdefault(current, {})[t] = [len(moves), sum(moves)]
    return periods


def study(tape, rows, times, base, targets, cal, groups):
    settle(rows, targets, cal)
    for r in rows:
        y = r["y"] = targets[r["origin"], r["city"]][0]
        loss = abs(y - r["cap"])
        r.update(delta=abs(r["value"] - y) - loss, half=abs(-r["value"] - y) - loss)
    result = {"timeline": times}
    for a in GROUPS:
        part = [r for r in rows if r["city"] in groups[a]]
        q = result[a] = assess(tape, part, times, base[a])
        diagnostics(q, times)
        q["stress"] = stress(times, q)
        if [
            (r["origin"], r["city"], r["value"]) for r in part if "D" in r["actions"]
        ] != [
            (r["origin"], r["city"], r["value"])
            for r in base[a]["ledger"]
            if "P" in r["actions"]
        ]:
            raise ValueError("changed parent actions")
        if any(
            q[tag]["scores"]["D"] != base[a][tag]["scores"]["P"]
            for tag in ("all", "recent", "late", "other", "outside")
        ):
            raise ValueError("different baseline")
    return result


def replay(panel, old, cal, base, book, span, mirror, loans):
    results = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        caps = capped(tape, g["groups"], span[s], mirror[s])
        if (
            min(v["retrieved"][:10] for v in loans.values()) <= tape[-1][1]
            or min(v["retrieved"] for v in book.values()) <= tape[-1][1]
        ):
            raise ValueError("review actual clocks")
        curve = {t: rates(loans, t, issued) for t, issued, _ in tape}
        drafts = {clock: plan(tape, s, book, clock, caps) for clock in CLOCKS}
        for times, rows in drafts.values():
            overlay(times, rows, curve)
        targets = labels(g["windows"], cal)
        z = results[s] = {
            "checks": {"independent": False},
            "unconditional": {
                a: counterfactual(
                    curve if a == "primary" else {t: curve[t] for t, _, _ in tape[19:]},
                    g["groups"][a],
                    caps,
                    targets,
                )
                for a in GROUPS
            },
        }
        for clock, (times, rows) in drafts.items():
            z[clock] = study(
                tape, rows, times, base[s][clock], targets, cal, g["groups"]
            )
    for a in GROUPS:
        for clock in CLOCKS:
            pair = dedup(
                [r for z in results.values() for r in z[clock][a]["ledger"]], "P"
            )
            for z in results.values():
                z[clock][a]["paired"] = pair
        for z in results.values():
            q = z["paired"][a]
            z["checks"][a] = (
                qualify(q)
                and q["unknown_net"] > 0
                and q["stress"]["distinct"] > 1
                and q["stress"]["drop"] > 0
                and z["strict"][a]["timing"]["P"]["net"] >= 0
            )
    return results
