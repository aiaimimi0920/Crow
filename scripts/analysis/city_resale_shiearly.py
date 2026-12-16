"""Separate current-price agreement from reversal outcomes, before and after funding data."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_shiwedge import summarize
from .city_resale_votetwin import CLOCK


def flags(values, h):
    a, b, c, d, e, f = [h * x for x in values]
    bank = min(a, b) > 2
    safe = max(c, d) < -200
    spread = min(e, f) > 202
    return (
        ("P" if bank and safe else "")
        + ("B" if bank and spread else "")
        + ("C" if bank else "")
        + ("D" if safe else "")
    )


def replay(g, cal, stage, calendar):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        q = calendar[w["origin"]]
        if q and q["span"][-1] >= w["issued_on"]:
            raise ValueError("unavailable rates")
        rows = {}
        sides = {}
        for k, c in w["cities"].items():
            h = c["forecast_sign"]["A"]
            x = cal[m][1][k] - 1000
            sides[k] = (
                "abstain"
                if not h
                else "flat"
                if not x
                else "same"
                if x * h > 0
                else "opposite"
            )
            if q and x * h > 0:
                rows[k] = {"actions": flags(q["twice"], h), "local_tick": x}
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "funded": bool(q),
                "sides": sides,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def diagnose(events):
    # Every item is (origin, city, forecast direction, net gain from reversing).
    events = sorted(events)
    net = Counter()
    for t, _, h, v in events:
        net[t, h] += v
    counts = Counter()
    next_date = {}
    spaced = 0
    for t, k, h, v in events:
        if v != 1:
            continue
        x = net[t, h]
        counts["gain" if x > 0 else "tie" if x == 0 else "loss"] += 1
        day = date.fromisoformat(t)
        if k not in next_date or day >= next_date[k]:
            spaced += 1
            next_date[k] = add_months(day.replace(day=1), 6)
    return {
        "n": len(events),
        "rescues": sum(counts.values()),
        "harm": sum(v < 0 for *_, v in events),
        "spaced_rescues": spaced,
        "by_batch": [counts[a] for a in ("gain", "tie", "loss")],
        "hindsight_only": sum(max(x, 0) for x in net.values()),
    }


def partition(ws, members):
    stats = {
        key: Counter(n=0, wrong=0, zero=0)
        for key in ("abstain", "flat", "same", "opposite")
    }
    events = []
    for w in ws:
        for k in members:
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            y = c["observed_sign"]
            key = w["sides"][k]
            stats[key].update(n=1, wrong=int(y * h < 0), zero=int(y == 0))
            if key == "same":
                events.append((w["origin"], k, h, -h * y))
    return {"partition": stats, "agreement": diagnose(events)}


def summarize_early(z, tape):
    summarize(z)
    for group, signal in z["signal"].items():
        members = z["groups"][group]
        seq = tape if group == "primary" else tape[19:]
        for name, ws in (
            ("all", seq),
            ("funded", [w for w in seq if w["funded"]]),
            ("recent", seq[-70:]),
        ):
            signal[name] = partition(ws, members)
        ledger = z["audit"][group]["ledger"]
        signal["arms"] = {
            a: diagnose(
                (r["origin"], r["city"], r["h"], r["net"])
                for r in ledger
                if a in r["actions"]
            )
            for a in "PBCD"
        }
