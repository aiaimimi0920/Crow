"""Contraction severity and sign-preserving attenuation on the same origin."""

import json
from collections import Counter
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_cashplace import action
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_stockyear import latest, valid
from .city_resale_yearmean import update
from .run_city_regime import _verified
from .run_city_resale_stockdrain import TURN, TURN_SHA, weekly_inputs
from .run_city_resale_stockyear import inputs

ORDER = ("drain_month", "drain_week", "gj")


def reports(doc):
    records, _ = inputs(doc)
    weekly, _ = weekly_inputs(doc)
    turn = json.loads(_verified(OUTPUT_ROOT / TURN, TURN_SHA))
    if turn["fields"][:2] != ["weekly_area_1000_sqm", "weekly_yoy_pct"]:
        raise ValueError("unexpected weekly area units")
    rows = []
    gj = [r for r in records if r["source"] == "GJ"]
    for r, f in zip(gj, turn["sources"], strict=True):
        if r["code"] != f["code"] or r["sha256"] != f["sha256"]:
            raise ValueError("mismatched weekly report")
        data = {}
        for city, v in f["cities"].items():
            area, wow = weekly[r["code"]]["cities"][city]
            if area != v[0] or type(wow) is not int or min(wow, v[1]) < -100:
                raise ValueError("invalid weekly changes")
            if area > 0:
                data[city] = [wow, v[1]]
        rows.append({**r, "demand": data})
    return rows


def pair(reports, t):
    a, b = (latest(reports, d) for d in (add_months(t, -1), t))
    if not a or not b or a["vendor"] != b["vendor"]:
        return None
    gap = (date.fromisoformat(b["cover"]) - date.fromisoformat(a["cover"])).days
    if not 21 <= gap <= 42:
        return None
    data = {}
    for city, changes in b["demand"].items():
        if city not in a["cities"] or city not in b["cities"]:
            continue
        x, y = a["cities"][city], b["cities"][city]
        if valid(x, "GJ") and valid(y, "GJ"):
            data[city] = {
                "used": changes,
                "longer": y[2] - x[2] > 1,
                "months": [x[2], y[2]],
            }
    return {"codes": [a["code"], b["code"]], "gap": gap, "cities": data}


def severity(source, values):
    # Lower bound on the magnitude of the larger and smaller drop, in 0.05 pp.
    scale = 1 if source == "drain_week" else 10
    return sorted(((-2 * v - 1) * scale for v in values), reverse=True)


def choose(w, k, bull):
    available = [name for name in ORDER if w[name] and k in w[name]["cities"]]
    if not available:
        return None
    src = available[0]
    row = w[src]["cities"][k]
    large, small = severity(src, row["used"])
    alarm = bull and row["longer"] and small > 0
    return {
        "available": available,
        "source": src,
        "bull": bull,
        "large": large,
        "small": small,
        "alarm": alarm,
        "severe": alarm and large > 1000,
        "both": alarm and small > 1000,
    }


def prediction(c, info):
    f = c["forecast_pct"]
    if f["A"] != f["J"]:
        flags = "PABCD"
    elif not info or not info["alarm"]:
        flags = ""
    elif info["both"]:
        flags = "PBCD"
    elif info["severe"]:
        flags = "PCD"
    else:
        flags = "C"
    r = update(c, flags)
    if flags == "C":
        r["forecast_pct"]["D"] = f["J"] / 2
    if (
        r["forecast_pct"]["A"] != f["A"]
        or r["forecast_sign"]["P"] != r["forecast_sign"]["D"]
    ):
        raise ValueError("changed reference or attenuation direction")
    return dict(r, shock=info)


def replay(seq, cal, lag, editions):
    tape = []
    for base in seq:
        history(cal, base, lag)
        w = {**base, "gj": pair(editions, date.fromisoformat(base["origin"]))}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            info = choose(w, k, f["A"] == f["J"] > 0)
            if info and info["source"] != "gj":
                label = "P" if info["source"] == "drain_month" else "D"
                if info["alarm"] != (label in c["drain_actions"]):
                    raise ValueError("changed parent exposure")
            cells[k] = prediction(c, info)
        tape.append({**w, "cities": cells})
    return tape


def summarize(rows, arm):
    key = {"P": "severe", "B": "both", "C": "alarm", "D": "severe"}[arm]
    moves = [r for r in rows if r[key]]
    reduced = [r for r in rows if arm == "D" and r["alarm"] and not r[key]]
    s = stress(moves)
    return {
        **s,
        "delta": s["delta"] + sum(r["attenuation"] for r in reduced),
        "attenuated": len(reduced),
        "without_beijing": sum(r["net"] for r in moves if r["city"] != "北京"),
        "without_2017": sum(r["net"] for r in moves if r["origin"][:4] != "2017"),
        "rescued": sum(r["net"] == 1 for r in moves),
        "lost": sum(r["net"] == -1 for r in moves),
    }


def ceiling(rows):
    # Post-hoc upper bounds only. Include the no-action alternative.
    cutoffs = {0, *(r["large"] for r in rows)}
    choices = []
    for threshold in sorted(cutoffs):
        moves = [r for r in rows if r["large"] > threshold]
        choices.append(
            {src: sum(r["net"] for r in moves if r["source"] == src) for src in ORDER}
        )
    return {
        "best_joint_net": max(sum(c.values()) for c in choices),
        "best_worst_source": max(min(c.values()) for c in choices),
    }


def audit(seq, keys, cal):
    rows = []
    counts: Counter[str] = Counter()
    for w in seq:
        for k in keys:
            c = w["cities"][k]
            z = c["shock"]
            if not z:
                continue
            src = z["source"]
            counts[src] += 1
            counts["overlap"] += int(len(z["available"]) > 1)
            counts[src + "_bull"] += int(z["bull"])
            if not z["alarm"]:
                continue
            f, y = c["forecast_pct"]["J"], c["observed_pct"]
            code = w[src]["id"] if src == "drain_month" else w[src]["codes"][1]
            rows.append(
                {
                    **action(w, k, cal),
                    **z,
                    "province": src,
                    "month": code,
                    "attenuation": abs(f / 2 - y) - abs(f - y),
                }
            )
    return {
        "counts": dict(counts),
        "ledger": rows,
        "post_hoc": ceiling(rows),
        **{a: summarize(rows, a) for a in "PBCD"},
    }
