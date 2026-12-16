"""Early Beijing signed resale reports: separate month-end flow from early flow."""

from calendar import monthrange
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_origintrace import apply
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def counts(m, start=1, end=None):
    end = end or monthrange(m.year, m.month)[1]
    return [
        end - start + 1,
        sum(m.replace(day=i).weekday() < 5 for i in range(start, end + 1)),
    ]


def compare(x, dx, y, dy):
    signs = []
    for a, b in zip(dx, dy, strict=True):
        signs.append(int(x[0] * b > y[1] * a) - int(x[1] * b < y[0] * a))
    return signs


def same(pair):
    return pair[0] if pair[0] == pair[1] else 0


def volume(old, month, items):
    if any(v["role"] in ("partial", "conflict") for v in items):
        return None, False
    full = [v["units"] for v in items if v["role"] == "full"]
    if old:
        if (
            old["month"] != str(month)[:7]
            or old["low"] > old["high"]
            or old["low"] <= 0
        ):
            raise ValueError("unmatched prior volume")
        return [min([old["low"], *full]), max([old["high"], *full])], bool(full)
    return ([min(full), max(full)], True) if full else (None, False)


def snapshot(t, archive, articles):
    at = date.fromisoformat(t)
    if at.day != 12 or archive["origin"] != t or archive["issued_on"] != t:
        raise ValueError("unexpected archive date")
    m = add_months(at.replace(day=1), -1)
    prior = add_months(m, -1)
    f, g = archive["cities"]["北京"]["volume"]["volumes"][:2]
    if any(r and r["last"] >= t for r in (f, g)):
        raise ValueError("late archived total")

    def available(month):
        return [
            r for r in articles if r["month"] == str(month)[:7] and r["published"] < t
        ]

    now = available(m)
    early = [r for r in now if r["role"] == "half"]
    if not early:
        return None
    (r,) = early
    e = r["units"]
    full, new = volume(f, m, now)
    prev, extra = volume(g, prior, available(prior))
    record = {
        "early": e,
        "explicit": "15日" in r["period"],
        "full": full,
        "previous_total": prev,
        "added": [new, extra],
    }
    if not full:
        return record
    if full[0] < e:
        raise ValueError("half exceeds entire month")
    late = [n - e for n in full]
    dl = counts(m, 16)
    record["late"] = late
    record["B"] = compare(late, dl, [e, e], counts(m, 1, 15))
    if prev:
        record["C"] = compare(late, dl, prev, counts(prior))
        record["D"] = compare(full, counts(m), prev, counts(prior))
    return record


def decision(v, h):
    if not v or not v["full"]:
        return None
    signals = {a: same(v.get(a, [0, 0])) for a in "BCD"}
    signals["P"] = signals["B"] if signals["B"] == signals["C"] else 0
    return dict(v, actions="".join(a for a in "PBCD" if signals[a] * h < 0))


def replay(g, snapshots):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        if w["issued_on"] < t:
            raise ValueError("cut after issue")
        r = decision(snapshots.get(t), w["cities"]["北京"]["forecast_sign"]["A"])
        rows = {"北京": r} if r else {}
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def breakdown(rows, other, previous):
    parts = {}
    for name, predicate in (
        ("common", lambda r: r["previous_total"]),
        ("dated", lambda r: r["explicit"]),
        ("early", lambda r: r["origin"] < "2015"),
        ("late", lambda r: r["origin"] >= "2015"),
        ("original", lambda r: not any(r["added"])),
    ):
        subset = [r for r in rows if predicate(r)]
        parts[name] = {a: summarize(subset, a) for a in "PBCD"}
    prior = {r["origin"]: r for r in other}
    if set(prior) != {r["origin"] for r in rows}:
        raise ValueError("unequal paired support")
    both = [r for r in rows if "P" in prior[r["origin"]]["actions"]]
    return {
        "parts": parts,
        "joint_action": summarize(both, "P"),
        "both_wrong": [
            r["origin"] for r in rows if r["net"] == prior[r["origin"]]["net"] == 1
        ],
        "from_right": [
            r["origin"] for r in rows if r["net"] == 1 and r["origin"] in previous
        ],
        "up": [sum(r["B"][i] > 0 for r in rows) for i in (0, 1)],
    }
