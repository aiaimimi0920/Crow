"""Multi-interval drift votes; retrospective event paths never enter the call."""

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_demand import FIELDS, confirm
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = "NBDLQFVMS"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def moves(ticks):
    return direction(prod(ticks) - 1000 ** len(ticks))


def votes(ticks, s):
    count = 0
    for i in range(len(ticks)):
        for j in range(i + 1, len(ticks) + 1):
            count += moves(ticks[i:j]) == s
    return count


def pace(records, w):
    r = latest(records, w["origin"], w["issued_on"])
    empty = {"all": 0, "funds": 0, "sales": 0, "level": confirm(r)["B"]}
    if not r:
        return empty
    m = date.fromisoformat(r["observation_month"] + "-01")
    q = add_months(m, -3)
    if q.year != m.year:
        return empty
    previous = next(
        (
            v
            for v in records
            if v["observation_month"] == str(q)[:7]
            and v["public_by_day"] < w["issued_on"]
        ),
        None,
    )
    if previous is None:
        return empty

    def shift(k):
        a, b = r[k], previous[k]
        if a is None or b is None:
            return 0
        return int(a > b + 1) - int(a < b - 1)

    d, b, s = map(shift, FIELDS[:3])
    return {
        **empty,
        "funds": d if d == b else 0,
        "sales": s,
        "all": s if d == b == s else 0,
    }


def quiet(ticks):
    return all(abs(v - 1000) < 10 for v in ticks)


def calls(n, ticks, macro):
    p = dict.fromkeys(ARMS, n)
    s = -direction(n)
    if not s or len(ticks) < 6 or not quiet(ticks[-3:]):
        return p
    near = votes(ticks[-3:], s) >= 4
    far = votes(ticks, s) >= 14
    strong = near and far
    change = macro["all"] == s
    tests = {
        "B": strong and change,
        "D": strong,
        "L": near,
        "Q": far,
        "F": strong and macro["level"] == s,
        "V": strong and macro["sales"] == s,
        "M": strong and macro["funds"] == s,
        "S": change and moves(ticks) == moves(ticks[-3:]) == s,
    }
    for a, active in tests.items():
        if active:
            p[a] = -n / 2
    return p


def path(gap, first, last, s):
    category = "quiet"
    for tag, values in (("gap", gap), ("front", first), ("late", last)):
        if not quiet(values):
            category = tag
            break
    shock = next((direction(v - 1000) for v in first if abs(v - 1000) >= 10), 0)
    return {
        "category": category,
        "both": bool(s) and moves(first) == moves(last) == -s,
        "follow": shock * s < 0,
    }


def replay(windows, clock, book, ids, train):
    own, _, reports = book
    rows = []
    for i, w in enumerate(windows):
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        t = date.fromisoformat(w["origin"]).replace(day=1)
        if m not in (add_months(t, -1), add_months(t, -2)):
            raise ValueError("unexpected price gap")
        macro = pace(reports, info)
        ready = i >= 36 + (4 if m == add_months(t, -1) else 5)
        cells = {}
        for k, c in w["cities"].items():
            size = 6 if add_months(m, -5) >= min(own) else 3
            ticks = prices(own, m, k, size, info["issued_on"])
            p = calls(c["forecast_pct"]["N"], ticks, macro)
            cells[k] = {**project(c, p), "eligible": ready and quiet(ticks[-3:])}
        rows.append({"origin": w["origin"], "cities": cells})
    # Diagnostic partition only after completing all forecasts.
    for w in rows:
        info = clock[w["origin"]]
        t = date.fromisoformat(w["origin"]).replace(day=1)
        size = 1 if str(add_months(t, -1))[:7] == info["reference_month"] else 2
        for k, c in w["cities"].items():
            if c["eligible"]:
                ticks = prices(own, add_months(t, 6), k, 6 + size, info["label_ready"])
                c["path"] = path(
                    ticks[:-6], ticks[-6:-3], ticks[-3:], c["forecast_sign"]["N"]
                )
    return rows


def audit(rows):
    by = defaultdict(list)
    actions = []
    for w in rows:
        for k, c in w["cities"].items():
            if c["forecast_sign"]["B"] != c["forecast_sign"]["N"]:
                actions.append(
                    [w["origin"], k, c["forecast_sign"]["B"], c["observed_sign"]]
                )
            if "path" in c:
                by[c["path"]["category"]].append(c)
    result = {}
    for tag, cs in by.items():
        errors = [c for c in cs if c["forecast_sign"]["N"] != c["observed_sign"]]
        follow = [c for c in cs if c["path"]["follow"]]
        result[tag] = {
            "n": len(cs),
            "missed": len(errors),
            "both": sum(c["path"]["both"] for c in errors),
            "material": sum(abs(c["observed_pct"]) >= 1 for c in errors),
            "follow_gain": sum(
                c["forecast_sign"]["N"] * c["observed_sign"] < 0 for c in follow
            ),
            "follow_loss": sum(
                c["forecast_sign"]["N"] == c["observed_sign"] for c in follow
            ),
            "impact": {a: paired(cs, a, "N") for a in ARMS[1:]},
        }
    return {"breakdown": result, "events": actions}


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "LQFVMS":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}
