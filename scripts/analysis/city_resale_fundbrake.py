"""Condition borrowing news on a dated change in the local price path."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_alarmcohort import distribution
from .city_resale_bankyear import outcomes
from .city_resale_bjfunding import CITY
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def margins(ticks, h):
    if len(ticks) != 6 or h not in (-1, 1):
        raise ValueError("invalid trend inputs")
    return [
        h
        * (
            prod(2 * x - j * h for x in ticks[:3])
            - prod(2 * x + j * h for x in ticks[3:])
        )
        for j in (0, 1)
    ]


def flags(opposed, center, robust):
    return "".join(
        a
        for a, ok in zip(
            "PBCD",
            (opposed and robust, opposed and center, robust, opposed and not robust),
            strict=True,
        )
        if ok
    )


def signals(g, cal, stage):
    frames = []
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        ms = [add_months(end, j) for j in range(-5, 1)]
        at = date.fromisoformat(w["issued_on"])
        if any(m in cal and cal[m][0] > at for m in ms):
            raise ValueError("unreleased month")
        frame = {}
        for k, r in w["cities"].items():
            h = r["forecast_sign"]["A"]
            if h and all(m in cal and k in cal[m][1] for m in ms):
                frame[k] = margins([cal[m][1][k] for m in ms], h)
        frames.append(frame)
    return frames


def replay(g, frames, ref):
    seq = []
    for w, f in zip(g["windows"], frames, strict=True):
        t = w["origin"]
        info = ref["evidence"].get(t, {})
        rows = {}
        h = w["cities"][CITY]["forecast_sign"]["A"]
        speed = info.get("speed", 0)
        if h and speed and CITY in f:
            a, b = f[CITY]
            rows[CITY] = {
                "actions": flags(speed * h < 0, a > 0, b > 0),
                "margin": [a, b],
                "speed": speed,
                "reports": info["reports"],
            }
        prev = ref["rows"].get(t, {}).get(CITY, {}).get("actions", "")
        if ("P" in prev) != any(
            a in rows.get(CITY, {}).get("actions", "") for a in "PD"
        ):
            raise ValueError("incomplete decomposition")
        seq.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return seq


def matched(rows, year):
    strata = defaultdict(list)
    for r in rows:
        key = (r["h"], r["margin"][1] > 0, r["origin"][:4] if year else "")
        strata[key].append(r)
    hist = Counter({0: 1})
    events = 0
    for batch in strata.values():
        n = sum("P" in r["actions"] for r in batch)
        if not n:
            continue
        events += int(n < len(batch))
        dist = distribution([r["net"] for r in batch], n)
        merged = Counter()
        for x, m in hist.items():
            for y, v in dist.items():
                merged[x + y] += m * v
        hist = merged
    net = sum(r["net"] for r in rows if "P" in r["actions"])
    total = sum(hist.values())
    return {
        "variable": events,
        "expected": sum(x * n for x, n in hist.items()) / total,
        "at_least": sum(n for x, n in hist.items() if x >= net),
        "total": total,
    }


def control(g, frames, tape):
    groups = g["groups"]
    out = {}
    for tag, keys in (
        ("beijing", [CITY]),
        ("three", [k for k in groups["primary"] if k != CITY]),
        *((k, groups[k]) for k in ("donors", "external", "market16")),
    ):
        all_rows = []
        matched_rows = []
        at_action = []
        ready = 0
        for w, f, b in zip(g["windows"], frames, tape, strict=True):
            bj = b["rows"].get(CITY)
            for k in keys:
                if k not in f:
                    continue
                ready += 1
                if f[k][1] <= 0:
                    continue
                c = w["cities"][k]
                x = c["forecast_pct"]["A"]
                y = c["observed_pct"]
                r = {
                    "net": int(x * y < 0) - int(x * y > 0),
                    "delta": abs(y + x / 2) - abs(y - x),
                }
                all_rows.append(r)
                if bj and w["cities"][CITY]["forecast_sign"]["A"] * x > 0:
                    matched_rows.append(r)
                    if "P" in bj["actions"]:
                        at_action.append(r)
        out[tag] = {
            "ready": ready,
            "all": outcomes(all_rows),
            "same": outcomes(matched_rows),
            "actions": outcomes(at_action),
        }
    return out


def diagnose(z, g, frames, tape):
    rows = z["audit"]["primary"]["ledger"]
    z["comparison"] = {"same_year": matched(rows, True), "all": matched(rows, False)}
    z["no_2017"] = {
        a: outcomes(
            [r for r in rows if a in r["actions"] and r["origin"][:4] != "2017"]
        )
        for a in "PBCD"
    }
    z["price_only"] = control(g, frames, tape)
