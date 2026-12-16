"""Audit strong-minus-weak decomposition and train only with strictly settled months."""

from collections import Counter, defaultdict, deque
from datetime import date
from math import prod
from statistics import fmean, median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_chainbias import predict
from .city_resale_flatfill import history
from .city_resale_localbond import interval
from .city_resale_pathrisk import ready


def gap(rows, exclude=None, h=None):
    places = defaultdict(list)
    for p, s, a, y in rows:
        if p != exclude and (h is None or direction(a) == h):
            places[p, s].append((y, a))
    sides = defaultdict(list)
    for (_, s), v in places.items():
        sides[s].append(tuple(fmean(x) for x in zip(*v, strict=True)))
    if not sides[1] or not sides[-1]:
        return None
    y, a = [
        fmean(x[i] for x in sides[1]) - fmean(x[i] for x in sides[-1]) for i in (0, 1)
    ]
    return [y, a, y - a, y - a / 2]


def mature(w, cal, m, at, mapping, omit):
    start = date.fromisoformat(w["origin"]).replace(day=1)
    dates = [add_months(start, i) for i in range(1, 7)]
    if dates[-1] >= m or any(cal[d][0] >= at for d in dates):
        raise ValueError("unsettled calibration target")
    prior = []
    for k, s in w["sides"].items():
        if s and k not in omit:
            y = (prod(cal[d][1][k] for d in dates) - 10**18) / 10**16
            prior.append((mapping[k], s, w["cities"][k]["forecast_pct"]["A"], y))
    return {p: v for p in set(mapping.values()) if (v := gap(prior, p)) is not None}


def shift(history_rows, p, s):
    seq = [month[p] for month in history_rows if p in month]
    if len(seq) < 3:
        return None
    return {
        "n": len(seq),
        "local": s * median(x[2] for x in seq) / 4,
        "overall": s * median(x[0] for x in seq) / 4,
    }


def replay(g, cal, lag, mapping, columns, calendar):
    tape = []
    cursor = 0
    book = deque(maxlen=12)
    for w in g["windows"]:
        t = w["origin"]
        m = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        while cursor < len(tape) and ready(tape[cursor], m, at, cal):
            book.append(
                mature(tape[cursor], cal, m, at, mapping, g["groups"]["primary"])
            )
            cursor += 1
        q = calendar[t]
        sides = {}
        if q["status"] == "ok":
            if q["last"] >= w["issued_on"]:
                raise ValueError("late bond close")
            grades = dict(zip(columns, q["side"], strict=True))
            sides = {k: grades[p] for k, p in mapping.items() if p in grades}
        moves = {}
        cells = {}
        for k, c in w["cities"].items():
            a = c["forecast_pct"]["A"]
            if (
                direction(a)
                and sides.get(k)
                and (d := shift(book, mapping[k], sides[k]))
            ):
                moves[k] = d
            values = predict(a, moves.get(k))
            signs = {b: direction(x) for b, x in values.items()}
            if any(bool(v) != bool(signs["A"]) for v in signs.values()):
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": values,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append(
            {
                "origin": t,
                "cities": cells,
                "sides": sides,
                "moves": moves,
                "last": tape[cursor - 1]["origin"] if moves else None,
            }
        )
    return tape


def summarize(series):
    # Reuse the identical month draws for overlapping triples.
    left = interval([v[:3] if v else None for v in series])
    right = interval([v[1:] if v else None for v in series])
    if left["months"]:
        left["mean"].append(right["mean"][-1])
        for a, b in zip(left["ci"], right["ci"], strict=True):
            a.append(b[-1])
    return left


def decompose(tape, mapping):
    monthly = {}
    for w in tape:
        if not w["sides"]:
            continue
        seq = []
        for k, s in w["sides"].items():
            if s:
                c = w["cities"][k]
                seq.append((mapping[k], s, c["forecast_pct"]["A"], c["observed_pct"]))
        groups = [v for h in (-1, 1) if (v := gap(seq, h=h))]
        monthly[w["origin"]] = {
            "raw": gap(seq),
            "matched": [fmean(x) for x in zip(*groups, strict=True)]
            if groups
            else None,
        }
    stats = {}
    ok = True
    for part, first in (("all", ""), ("late", "2022-01")):
        stats[part] = {
            a: summarize([r[a] for t, r in monthly.items() if t >= first])
            for a in ("raw", "matched")
        }
        q = stats[part]["matched"]
        ok &= q["empty"] == 0 and min(q["ci"][0][i] for i in (0, 2, 3)) > 0
    return {"monthly": monthly, "stats": stats, "ok": ok}


def support(tape, keys):
    out = {}
    for part, early in (("early", True), ("late", False)):
        by = {a: Counter() for a in ("visible", "extreme", "trained", "cross")}
        last = {}
        for i, w in enumerate(tape):
            if (w["origin"] < "2022-01") != early:
                continue
            for k in keys:
                if k not in w["sides"]:
                    continue
                c = w["cities"][k]
                y = c["observed_sign"]
                a, p = (c["forecast_sign"][b] for b in "AP")
                for name, active in zip(
                    by, (True, w["sides"][k], k in w["moves"], p != a), strict=True
                ):
                    if not active:
                        continue
                    r = by[name]
                    r["n"] += 1
                    r["saved"] += int(a != y == p)
                    r["lost"] += int(a == y != p)
                    if a * y == -1:
                        r["possible"] += 1
                        if i - last.get((name, k), -6) >= 6:
                            r["spaced"] += 1
                            last[name, k] = i
        out[part] = {k: dict(v) for k, v in by.items()}
    return out
