"""Trace each T first fall to the local, market or later layer before scoring."""

from datetime import date
from itertools import pairwise
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bulltwin import aligned
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthflow import assess, flow, plan, qualify
from .city_resale_synthfold import amount
from .city_resale_synthrate import capped
from .city_resale_synthshock import markets
from .city_resale_turnfern import settle
from .city_resale_votetwin import CLOCK, audit
from .run_city_early_cross import cold


def overlay(raw, ticks):
    dissent = sum(direction(v - 1000) * direction(raw) < 0 for v in ticks)
    return -raw / 2 if dissent * 3 >= len(ticks) * 2 else raw


def trace(ticks, peers, others):
    raw = cold(ticks)
    return {
        "three": direction(prod(ticks) - 10**9),
        "last": direction(ticks[-1] - 1000),
        "cold": raw,
        "market": overlay(raw, peers),
        "all_other": overlay(raw, others),
    }


def reconstruct(simple, twins, cal, stage):
    states = {}
    panels = {}
    for name in ("market52", "market16"):
        rows = []
        windows = simple[name]["primary"][stage]["windows"]
        for w, v in zip(windows, twins["windows"][19:], strict=True):
            if any(w[a] != v[a] for a in CLOCK):
                raise ValueError("changed simple clock")
            t = w["origin"]
            m = date.fromisoformat(w["reference_month"] + "-01")
            source = [cal[add_months(m, i)] for i in (-2, -1, 0)]
            if any(str(day) > w["issued_on"] for day, _ in source):
                raise ValueError("unpublished simple price")
            keys = set(w["cities"])
            pool = set(v["cities"]) - keys
            if len(keys) != int(name[-2:]) or len(pool) != 68 - len(keys):
                raise ValueError("different simple panel")
            latest = source[-1][1]
            peers = [latest[j] for j in pool]
            cells = {}
            for k, c in w["cities"].items():
                x = trace(
                    [p[k] for _, p in source],
                    peers,
                    [latest[j] for j in v["cities"] if j != k],
                )
                n = x["market"]
                if (
                    n != c["forecast_pct"]["N"]
                    or x["cold"] != c["forecast_pct"]["U"]
                    or (t, k) in states
                ):
                    raise ValueError("simple reconstruction mismatch")
                states[t, k] = x
                l = v["cities"][k]["forecast_pct"]["T"]
                cells[k] = {
                    **c,
                    "forecast_pct": {"N": n, "L": l},
                    "forecast_sign": {"N": direction(n), "L": direction(l)},
                }
            rows.append({"origin": t, "cities": cells})
        panels[name] = rows
    return states, panels


def mechanism(x):
    if x["market"] >= 0:
        return "later"
    if x["cold"] >= 0:
        return "market"
    return "last" if x["three"] > 0 else "cumulative"


def forced_up(x):
    return x["market"] > 0 > x["cold"]


def annotate(r, before, now):
    kind = mechanism(now)
    active = r["cap"] < 0
    local = active and kind == "last" and before["cold"] > 0
    vote = active and r["win"]
    mask = (
        ("P" if local and vote else "")
        + ("B" if vote else "")
        + ("C" if local else "")
        + ("D" if vote and not local else "")
    )
    r.update(
        mechanism=kind,
        release=forced_up(before) and not forced_up(now),
        trace=[before, now],
        actions=mask,
        value=amount(r["R"], r["cap"]) if mask else r["cap"],
    )


def split(rows):
    return {
        "all": flow(rows),
        "win": flow([r for r in rows if r["win"]]),
        "held": flow([r for r in rows if r["win"] and r["cap"] > 0]),
        "remaining": flow([r for r in rows if "B" in r["actions"]]),
        "changed_pool": flow(
            [
                r
                for r in rows
                if "B" in r["actions"]
                and direction(r["trace"][1]["all_other"])
                != direction(r["trace"][1]["market"])
            ]
        ),
    }


def replay(panel, old, cal, prior, twin, span, mirror, simple, anchor):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        signs = aligned(g, twin[s])
        states, panels = reconstruct(simple, twin[s], cal, s)
        folds, totals = markets(tape, g["groups"])
        caps = capped(tape, g["groups"], span[s], mirror[s])
        rows = plan(tape, s, signs, folds, totals, caps)
        prev = {b[0]: a[0] for a, b in pairwise(tape)}
        for r in rows:
            t, k = r["origin"], r["city"]
            annotate(r, states[prev[t], k], states[t, k])
        for name, batch in panels.items():
            audit(batch, anchor[s]["results"][name])
        targets = labels(g["windows"], cal)
        settle(rows, targets, cal)
        for r in rows:
            y = r["y"] = targets[r["origin"], r["city"]][0]
            loss = abs(y - r["cap"])
            r.update(delta=abs(y - r["value"]) - loss, half=abs(y + r["value"]) - loss)
        z = out[s] = {"checks": {"independent": False}}
        for a in GROUPS:
            part = [r for r in rows if r["city"] in g["groups"][a]]
            q = z[a] = assess(part, tape, prior[s][a])
            q["causes"] = {
                name: split([r for r in part if r["mechanism"] == name])
                for name in ("later", "market", "last", "cumulative")
            }
            q["release"] = split([r for r in part if r["release"]])
    for a in GROUPS:
        pair = dedup([r for z in out.values() for r in z[a]["ledger"]], "P")
        for z in out.values():
            z[a]["paired"] = pair
            z["checks"][a] = qualify(z[a])
    return out
