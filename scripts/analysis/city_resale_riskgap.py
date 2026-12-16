"""Compare risks only when the old and new calls concern the same six months."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from . import city_resale_pairrisk as prior
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def snapshot(cells):
    out = {}
    scores = {k: c["risk"] for k, c in cells.items() if c["risk"]}
    if len(scores) < 2:
        return out
    for arm in "HA":
        values = {k: round(q[arm], 9) for k, q in scores.items()}
        for k, v in values.items():
            peers = [x for u, x in values.items() if k != u]
            votes = sum(int(v > x) + int(v >= x) for x in peers)
            out.setdefault(k, {})[arm] = (v, Fraction(votes, 2 * len(peers)))
    return {k: (cells[k]["forecast_pct"]["D"], q) for k, q in out.items()}


def decide(f, old, now, last):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p["N"] = f["N"]
    if not old or not now or direction(old[0]) * direction(d) != -1:
        return p, None
    if d != now[0]:
        raise ValueError("unmatched risk forecast")
    raw, rank = [a > b for a, b in zip(now[1]["H"], old[1]["H"], strict=True)]
    both = raw and rank
    current = all(a > b for a, b in zip(now[1]["A"], old[1]["A"], strict=True))
    flags = {
        "B": both,
        "A": raw,
        "C": rank,
        "Y": current,
        "P": both and abs(d) < abs(old[0]),
        "H": True,
        "R": both and (last - 1000) * d <= 0,
    }
    p.update({a: old[0] for a, flag in flags.items() if flag})
    return p, str(int(raw)) + str(int(rank))


def earlier(windows, clock, book, ids, train):
    data, aux = book
    stage, seq, panels = data
    if stage != "revision":
        return {}
    first = {w["origin"]: w for w in seq["initial"]}
    for t, info in first.items():
        if (
            info["issued_on"] >= clock[t]["issued_on"]
            or info["target_month"] != clock[t]["target_month"]
        ):
            raise ValueError("ineligible earlier forecast")
    old = panels["simple" if windows is panels["current"] else "joint"]
    reverse = ("initial", seq, {"joint": windows, "current": None})
    return {
        w["origin"]: snapshot(w["cities"])
        for w in prior.replay(old, first, (reverse, aux), ids, train)
    }


def replay(windows, clock, book, ids, train):
    initial = earlier(windows, clock, book, ids, train)
    cal = book[1][0][0]
    out = []
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        info = clock[t]
        m = info["reference_month"]
        latest = cal[date.fromisoformat(m + "-01")]
        if latest["public_by_day"] > info["issued_on"]:
            raise ValueError("late local price")
        now = snapshot(w["cities"])
        before = initial.get(t, {})
        cells = {}
        for k, c in w["cities"].items():
            f, tag = decide(
                c["forecast_pct"], before.get(k), now.get(k), latest["ticks"][k][0]
            )
            cells[k] = {**project(c, f), "year_end": m, "risk_gap": tag}
        out.append({"origin": t, "cities": cells})
    return out


def random_control(rows):
    groups = defaultdict(list)
    expected = Fraction()
    all_selected = partial = 0
    for w in rows:
        for s in (-1, 1):
            changes = []
            for c in w["cities"].values():
                tag = c.get("risk_gap")
                if tag and c["forecast_sign"]["D"] == s:
                    gain = -s * c["observed_sign"]
                    groups[tag].append(gain)
                    changes.append((tag == "11", gain))
            selected = sum(a for a, _ in changes)
            if selected:
                all_selected += int(selected == len(changes))
                partial += int(selected != len(changes))
                expected += Fraction(
                    selected * sum(v for _, v in changes), len(changes)
                )
    return {
        "by_case": {k: [len(v), sum(v)] for k, v in groups.items()},
        "full": all_selected,
        "partial": partial,
        "expected": str(expected),
    }


def audit(rows):
    return {
        **yearly.audit(rows),
        "gap": random_control(rows),
        "gap_post": random_control([w for w in rows if w["origin"] >= "2022-01"]),
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        checks[name + "_vs_random"] = a["pairs"]["B-D"]["net"] > Fraction(
            a["audit"]["gap"]["expected"]
        )
    return {}
