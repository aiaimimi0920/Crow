"""Test reversal alerts against implied single-month demand at the issue date."""

from datetime import date

from .city_fold_harness import project
from .city_resale_funddiff import bounds
from .city_resale_qcooling import study
from .city_resale_qshadow import read, risk
from .city_resale_vetoshare import gain
from .city_sales import FIELDS, signal

PAIRS = (
    "J-N",
    "B-J",
    "B-N",
    "E-J",
    "E-N",
    "B-E",
    "A-J",
    "M-J",
    "L-J",
    "P-J",
    "T-J",
    "T-B",
)


def single(now, old, g, h):
    if now is None or old is None or now - old <= 1:
        return None
    a, b, base_low, _ = bounds(now, g)
    x, y, _, last_high = bounds(old, h)
    if base_low <= last_high:
        return None
    lo, hi = (a - y) / 2, (b - x) / 2
    return {"sign": int(lo > 0) - int(hi < 0), "low": float(lo), "high": float(hi)}


def demand(cal, amounts, issued, vote):
    report = signal(cal, date.fromisoformat(issued))
    diffs = report.get("delta_tenths")
    s = int(min(diffs) > 1) - int(max(diffs) < -1) if diffs else 0
    if vote != s:
        raise ValueError("different sales impulse")
    if not s:
        return None
    old, now = report["dependencies"]
    prior, current = [cal[date.fromisoformat(t + "-01")][1] for t in (old, now)]
    result = {"reports": [old, now], "public": report["ready_on"]}
    for i, k in enumerate(FIELDS):
        amount = single(amounts[now][i], amounts[old][i], current[k], prior[k])
        result[k] = {"rate": current[k], "flow": amount}
    return result


def choose(c, old, net, high, votes, data):
    f = c["forecast_pct"]
    s = c["forecast_sign"]["J"]
    p = dict.fromkeys("JEBAMLPT", f["J"])
    p["N"] = f["N"]
    if (
        not s
        or high
        or net * s <= 0
        or old != (s, s)
        or c["forecast_sign"]["U"] != s
        or c["forecast_sign"]["N"] != s
        or votes["S"] != -s
        or votes["W"] != -s
        or votes["C"] == -s
    ):
        return p
    x, y = [data[k] for k in FIELDS]
    a, m = [r["flow"]["sign"] if r["flow"] else 0 for r in (x, y)]
    both = a == m == -s
    if both:
        p["T"] = -f["J"] / 2
    if votes["C"] == s:
        flags = {
            "E": True,
            "B": both,
            "A": a == -s,
            "M": m == -s,
            "L": all(r["rate"] * s < 0 for r in (x, y)),
            "P": a == m == s,
        }
        p.update({k: -f["J"] / 2 for k, yes in flags.items() if yes})
    return p


def replay(rows, cal, peer, bands, groups, clock):
    seq = []
    prev = {}
    for w in rows:
        t, day = w["origin"], w["issued_on"]
        meta, data = clock[t]
        if any(
            w[k] != meta[k] for k in ("issued_on", "reference_month", "target_month")
        ):
            raise ValueError("mixed editions")
        m = date.fromisoformat(w["reference_month"] + "-01")
        net, local = read(cal, peer, bands, m, day, groups)
        cells = {}
        for k, c in w["cities"].items():
            high = risk(c["forecast_pct"]["U"], local[k])
            p = choose(c, prev.get(k), net, high, meta["votes"], data)
            cells[k] = project(c, p)
            prev[k] = tuple(c["forecast_sign"][a] for a in "JN")
        seq.append({**w, "cities": cells})
    return seq


def audit(rows, a, b):
    # The frozen spread() requires at least one event. An empty action set
    # has zero gain but no defined mean across action months.
    if not any(
        c["forecast_sign"][a] != c["forecast_sign"][b]
        for w in rows
        for c in w["cities"].values()
    ):
        return {
            **dict.fromkeys(
                ("n", "cities", "months", "net", "omit_year", "spaced", "outside"), 0
            ),
            "equal_month": None,
            "tape": [],
        }
    z = study([{**w, "quarter": None, "month": None} for w in rows], a, b)
    z["tape"] = [{k: v[k] for k in ("origin", "n", "net")} for v in z["tape"]]
    return z


def reports_used(rows, clock):
    tape = []
    for w in rows:
        events = []
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f["J"] == f["E"] == f["T"]:
                continue
            arm = "E" if f["E"] != f["J"] else "T"
            events.append([k, f["J"], gain(c, arm, "J")])
        if events:
            meta, data = clock[w["origin"]]
            tape.append(
                {
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "credit": meta["votes"]["C"],
                    "demand": data,
                    "changes": events,
                }
            )
    return tape
