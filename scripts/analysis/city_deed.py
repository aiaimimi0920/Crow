"""Turn public tax amounts into non-overlapping season-matched flow signals."""

from __future__ import annotations

from collections import Counter
from datetime import date

from .city_direction import direction
from .city_pmi_local import ratio_side
from .city_pmi_once import prices

ARMS = "BDLTGCH"


def flows(rows: list) -> list:
    """Expressions in original report amounts; keep negative weights until cancellation."""
    cumulative = None
    result = []
    for i, r in enumerate(rows):
        if i % 11 == 0:
            cumulative = Counter()
        current = Counter({i: 1})
        if r["scope"] == "missing":
            item = cumulative = None
        elif r["scope"] == "single":
            item = current
            if cumulative is not None:
                cumulative.update(current)
        elif r["scope"] == "ytd":
            item = None if cumulative is None else current.copy()
            if item is not None:
                item.subtract(cumulative)
            cumulative = current
        else:
            raise ValueError("unrecognized fiscal scope")
        result.append(item)
    return result


def compare(rows: list, terms: list, i: int) -> dict | None:
    if i < 13:
        return None
    diff = Counter()
    for j in range(i - 2, i + 1):
        a, b = terms[j], terms[j - 11]
        if a is None or b is None:
            return None
        diff.update(a)
        diff.subtract(b)
    radius = sum(abs(q) for q in diff.values())
    result = {}
    for k in ("deed", "land_vat"):
        twice = 2 * sum(q * int(rows[j][k]) for j, q in diff.items() if q)
        result[k] = {
            "bounds_half_yi": [twice - radius, twice + radius],
            "side": int(twice > radius) - int(twice < -radius),
        }
    return result


def signals(rows: list) -> list:
    terms = flows(rows)
    out = []
    for i, r in enumerate(rows):
        previous = out[i - 3]["current"] if i >= 3 else None
        current = compare(rows, terms, i)
        votes = {
            "D": 0,
            "L": current["deed"]["side"] if current else 0,
            "T": 0,
            "G": out[-1]["votes"]["D"] if out else 0,
        }
        if current and previous:
            for a, k in (("D", "deed"), ("T", "land_vat")):
                side = current[k]["side"]
                if side * previous[k]["side"] == -1:
                    # previous is not the previous single report, but the prior three.
                    votes[a] = side
        votes["C"] = votes["D"] if votes["D"] == votes["T"] else 0
        out.append(
            {
                "month": r["observation_month"],
                "public": r["public"],
                "current": current,
                "previous": previous,
                "votes": votes,
            }
        )
    return out


def visible(series: list, at: str) -> dict | None:
    return next((r for r in reversed(series) if r["public"] < at), None)


def predict(n: float, v: dict, speed: int) -> dict:
    side = direction(n)
    local = side * speed < 0
    p = {"N": n}
    for k in "DLTGC":
        p[k] = -n / 2 if (local or k == "D") and v.get(k, 0) * side < 0 else n
    p["B"] = p["D"] if local else n
    p["H"] = n / 2 if p["B"] != n else n
    return p


def project(w: dict, cal: dict, signal: dict | None) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    batch = {}
    v = signal["votes"] if signal else {}
    if signal and signal["public"] >= w["issued_on"]:
        raise ValueError("unpublished tax signal")
    for k, c in w["cities"].items():
        speed = 0
        if any(v.values()):
            a, b, z = prices(cal, m, k, 3, w["issued_on"])
            speed = ratio_side([z, z], [a, b])
        p = predict(c["forecast_pct"]["N"], v, speed)
        p["U"] = c["forecast_pct"]["U"]
        batch[k] = {
            "forecast_pct": p,
            "forecast_sign": {a: direction(q) for a, q in p.items()},
            "observed_sign": c["observed_sign"],
            "observed_pct": c["observed_pct"],
        }
    return {"origin": w["origin"], "cities": batch}


def majority(rows: list, clock: dict) -> list:
    events = []
    seen = set()
    for w in rows:
        t = w["origin"]
        r = clock[t]["signal"]
        if not r or not r["votes"]["D"] or r["month"] in seen:
            continue
        seen.add(r["month"])
        cs = list(w["cities"].values())
        actual = sum(c["observed_sign"] for c in cs)
        base = sum(c["forecast_sign"]["N"] for c in cs)
        changes = {
            k: int(c["forecast_sign"]["B"] == c["observed_sign"])
            - int(c["forecast_sign"]["N"] == c["observed_sign"])
            for k, c in w["cities"].items()
            if c["forecast_sign"]["B"] != c["forecast_sign"]["N"]
        }
        events.append(
            {
                "origin": t,
                "end": r["month"],
                "issued_on": clock[t]["issued_on"],
                "vote": r["votes"]["D"],
                "truth_balance": actual,
                "baseline_balance": base,
                "changes": changes,
            }
        )
    return events
