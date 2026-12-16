"""Cross-fit the reliability of already issued reversal scores, never relabel a forecast."""

from collections import deque
from datetime import date
from fractions import Fraction
from math import fsum

from .city_resale_bearbase_metrics import blocks, report
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathquota import folds
from .city_resale_pathrank import mature
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK

UNIT = 10**12


def stats(rows):
    p = [(round(v * UNIT), y) for v, y in rows]
    return (
        len(p),
        sum(y for _, y in p),
        sum(x * y for x, y in p) * UNIT,
        sum(x * x for x, _ in p),
    )


def factor(numerator, denominator):
    return (
        min(Fraction(numerator, denominator), Fraction(1))
        if denominator
        else Fraction(0)
    )


def calibrate(book):
    used = [r for r in book if r[0]]
    if len(used) < 12:
        return None
    n, up, num, den = map(sum, zip(*used, strict=True))
    equal = factor(
        sum(Fraction(a, k) for k, _, a, _ in used),
        sum(Fraction(b, k) for k, _, _, b in used),
    )
    reduced = []
    rows = list(book)
    for i in range(len(rows) - 5):
        cut = [r for r in rows[i : i + 6] if r[0]]
        if len(used) - len(cut) >= 12:
            reduced.append(
                factor(num - sum(r[2] for r in cut), den - sum(r[3] for r in cut))
            )
    return {
        "n": n,
        "up": up,
        "months": len(used),
        "w": factor(num, den),
        "equal": equal,
        "range": [min(reduced), max(reduced)] if reduced else [],
        "unsupported": len(rows) - 5 - len(reduced),
    }


def predict(p, params):
    value = Fraction(round(p * UNIT), UNIT)

    def rounded(w):
        return round(value * w * UNIT) / UNIT

    scores = {
        "P": rounded(params["w"]),
        "B": p,
        "C": round(Fraction(params["up"] * UNIT, params["n"])) / UNIT,
        "D": rounded(params["equal"]),
    }
    actions = "".join(k for k in "PBCD" if scores[k] > 0.5)
    kept = (
        "P" in actions
        and params["unsupported"] == 0
        and rounded(params["range"][0]) > 0.5
    )
    return {"scores": scores, "actions": actions, "stable": kept}


def replay(g, cal, stage, prior):
    plans = folds(g["groups"])
    pools = set().union(*(pool for _, pool in plans.values()))
    books = {k: deque(maxlen=36) for k in plans}
    pending = deque()
    tape = []
    last = None
    for w in g["windows"]:
        t = w["origin"]
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = date.fromisoformat(w["issued_on"])
        while pending and ready(pending[0], m, at, cal):
            old = pending.popleft()
            last = old["origin"]
            data = prior["rows"].get(last, {})
            labels = mature(old, dict.fromkeys(data, (-1,)), pools, cal, m, at)
            for name, (_, pool) in plans.items():
                books[name].append(
                    stats(
                        [
                            (data[k]["scores"]["P"], labels[k])
                            for k in sorted(pool.intersection(data))
                        ]
                    )
                )
        pending.append(w)
        rows, models = {}, {}
        available = prior["rows"].get(t, {})
        for name, (members, pool) in plans.items():
            if pool.intersection(members):
                raise ValueError("calibration overlap")
            params = calibrate(books[name])
            if not params:
                continue
            models[name] = {
                **params,
                "w": float(params["w"]),
                "equal": float(params["equal"]),
                "range": list(map(float, params["range"])),
            }
            for k in members:
                if k in available:
                    rows[k] = dict(
                        predict(available[k]["scores"]["P"], params), fold=name
                    )
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append(
            {
                **{a: w[a] for a in CLOCK},
                "cities": cells,
                "rows": rows,
                "fits": models,
                "last": last,
            }
        )
    return tape


def audit(tape, keys):
    out = {}
    for tag in ("all", "recent", "late", "outside"):
        seq = tape[-70:] if tag == "recent" else tape
        months = []
        stable = []
        for w in seq:
            if tag == "late" and w["origin"][:4] < "2022":
                continue
            cells = []
            for k in keys:
                if (tag == "outside" and k == "北京") or k not in w["rows"]:
                    continue
                r = w["rows"][k]
                y = w["cities"][k]["observed_sign"]
                cells.append(({**r["scores"], "Z": 0}, y))
                if r["stable"]:
                    stable.append(y)
            months.append(cells)
        result = out[tag] = report(months)
        result["Z"] = {
            "expected": 0,
            "brier": result["up"] / result["n"] if result["n"] else None,
            "n": 0,
            "saved": 0,
            "wrong": 0,
        }
        result["stable"] = {"n": len(stable), "net": sum(stable)}
        result["gain"] = {}
        for a in "BCDZ":
            gains = [
                (
                    len(v),
                    fsum((s[a] - (y > 0)) ** 2 - (s["P"] - (y > 0)) ** 2 for s, y in v),
                )
                for v in months
            ]
            result["gain"][a] = blocks(gains)
    return out


def passes(r):
    for tag in ("all", "recent", "outside"):
        z = r[tag]
        if not z["n"] or any(
            z["P"]["brier"] >= z[a]["brier"] for a in ("BCDZ" if tag == "all" else "BZ")
        ):
            return False
    return all(
        r["all"]["gain"][a]["valid"] == 4000 and r["all"]["gain"][a]["interval"][0] > 0
        for a in "BZ"
    )
