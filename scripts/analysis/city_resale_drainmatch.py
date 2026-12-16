"""Compare warning cities with equally bullish forecasts before observing labels."""

from collections import defaultdict
from math import fsum
from statistics import mean

from .city_resale_cashplace import action
from .city_resale_drainshock import ORDER, choose
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_yearmean import update

MODES = ("nearest", "close", "edition")


def match(city, calls, alerts, available):
    """Same panel, same issue. Do not rank peers by outcomes or by price speed."""
    f = calls[city]
    same = alerts[city]
    distances = sorted(
        (abs(v - f), k) for k, v in calls.items() if k not in alerts and v > 0
    )
    nearest = distances[0][1] if distances else None
    return {
        "nearest": nearest,
        "close": nearest if distances and distances[0][0] <= 0.30 + 1e-12 else None,
        "edition": next((k for _, k in distances if same in available[k]), None),
    }


def decision(ticks, peer):
    x, y, z = ticks
    lagging = peer is not None and z + 1 < peer
    slower = 2 * (z + 1) < x + y
    return (
        ("P" if lagging and slower else "")
        + ("B" if lagging else "")
        + ("D" if slower else "")
    )


def plan(w, members, cal, months):
    calls, alerts, available = {}, {}, {}
    for k in members:
        c = w["cities"][k]
        f = c["forecast_pct"]
        if f["A"] != f["J"] or f["A"] <= 0:
            if c["drain_peer"] or f["C"] != f["A"]:
                raise ValueError("unexpected parent alert")
            continue
        calls[k] = f["A"]
        info = choose(w, k, True)
        available[k] = info["available"] if info else []
        if info and info["alarm"]:
            alerts[k] = info["source"]
        old = c["drain_peer"]
        if (old and old["source"]) != alerts.get(k) or (
            f["C"] != (f["A"] / 2 if k in alerts else f["A"])
        ):
            raise ValueError("different alert set")
    plans = {}
    for k, src in alerts.items():
        peers = match(k, calls, alerts, available)
        peer = peers["nearest"]
        ticks = [cal[m][1][k] for m in months]
        last = cal[months[-1]][1][peer] if peer else None
        plans[k] = {
            "source": src,
            "peers": peers,
            "ticks": ticks,
            "peer_last": last,
            "actions": decision(ticks, last),
        }
    return plans


def replay(g, cal, lag):
    panels = [set(g["groups"][k]) for k in ("joint", "market16")]
    if panels[0] & panels[1] or not set(g["groups"]["primary"]) <= panels[0]:
        raise ValueError("overlapping or displaced panels")
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        keys = set(w["cities"])
        if keys != (set(g["groups"]["primary"]) if i < 19 else set.union(*panels)):
            raise ValueError("different opportunities")
        plans = {}
        for pool in panels:
            plans.update(plan(w, pool & keys, cal, months))
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            actions = plans[k]["actions"] if k in plans else ""
            r = update(c, "PABCD" if f["A"] != f["J"] else actions)
            r["forecast_pct"]["C"] = f["C"]
            if r["forecast_pct"]["A"] != f["A"] or (
                r["forecast_sign"]["C"] != c["forecast_sign"]["C"]
            ):
                raise ValueError("anchor or coverage changed")
            cells[k] = dict(r, drain_match=plans.get(k))
        tape.append({**w, "cities": cells})
    return tape


def saving(f, y, cut):
    return abs(f - y) - abs(f - cut - y)


def contrast(c, other):
    f, p = (v["forecast_pct"]["A"] for v in (c, other))
    y, z = (v["observed_pct"] for v in (c, other))
    cut = min(f, p) / 2
    a, b = saving(f, y, f / 2), saving(p, z, p / 2)
    return {
        "gap": abs(f - p),
        "saved": a,
        "control": b,
        "normalized": 2 * (a / f - b / p),
        "common": saving(f, y, cut) - saving(p, z, cut),
        "down": int(y < 0),
        "control_down": int(z < 0),
    }


def pairs(rows, mode):
    matched = [(r, r["pairs"][mode]) for r in rows if mode in r["pairs"]]
    if not matched:
        return {"n": 0, "unmatched": len(rows), "better": False}
    monthly: dict[str, float] = defaultdict(float)
    for r, v in matched:
        monthly[r["origin"]] += v["common"]
    out = {k: fsum(v[k] for _, v in matched) for k in ("saved", "control", "common")}
    norm = mean(v["normalized"] for _, v in matched)
    return {
        **out,
        "n": len(matched),
        "unmatched": len(rows) - len(matched),
        "distinct_controls": len({(r["origin"], r["peers"][mode]) for r, _ in matched}),
        "down": sum(v["down"] for _, v in matched),
        "control_down": sum(v["control_down"] for _, v in matched),
        "mean_gap": mean(v["gap"] for _, v in matched),
        "normalized_mean": norm,
        "wins": sum(v > 1e-12 for v in monthly.values()),
        "losses": sum(v < -1e-12 for v in monthly.values()),
        "months": len(monthly),
        "without_beijing": fsum(
            v["common"]
            for r, v in matched
            if "北京" not in (r["city"], r["peers"][mode])
        ),
        "without_2017": fsum(v for m, v in monthly.items() if not m.startswith("2017")),
        "better": out["common"] > 1e-12 and norm > 1e-12,
    }


def moves(rows, arm):
    if arm == "C":
        return {"net": 0, "delta": fsum(r["attenuation"] for r in rows)}
    changed = [r for r in rows if arm in r["actions"]]
    return {
        **stress(changed),
        "without_beijing": sum(r["net"] for r in changed if r["city"] != "北京"),
        "without_2017": sum(r["net"] for r in changed if r["origin"][:4] != "2017"),
    }


def audit(seq, members, cal):
    rows = []
    for w in seq:
        for k in members:
            c = w["cities"][k]
            plan = c["drain_match"]
            if not plan:
                continue
            src = plan["source"]
            report = w[src]
            f = c["forecast_pct"]["A"]
            rows.append(
                {
                    **action(w, k, cal),
                    **plan,
                    "province": src,
                    "month": report["id"] if src == ORDER[0] else report["codes"][1],
                    "attenuation": -saving(f, c["observed_pct"], f / 2),
                    "pairs": {
                        mode: contrast(c, w["cities"][v])
                        for mode, v in plan["peers"].items()
                        if v
                    },
                }
            )
    return {
        "ledger": rows,
        "matches": {m: pairs(rows, m) for m in MODES},
        **{a: moves(rows, a) for a in "PBCD"},
    }
