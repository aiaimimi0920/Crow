"""Is the same city's intraday rank fresher than its rank a year ago?"""

from collections import defaultdict
from datetime import date
from itertools import combinations
from statistics import fmean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_chainbias import predict
from .city_resale_flatfill import history
from .city_resale_localbond import interval


def pairs(calls, now, old):
    if not now or not old:
        return []

    def gap(q, i, j):
        return direction(sum(q["votes"][i][1]) - sum(q["votes"][j][1]))

    rows = []
    for i, j in combinations(
        sorted(calls.keys() & now["votes"].keys() & old["votes"].keys()), 2
    ):
        if not calls[i] or calls[i] != calls[j]:
            continue
        a, b = gap(now, i, j), gap(old, i, j)
        if a and b:
            rows.append((i, j, a, b))
    return rows


def shifts(rows):
    by = defaultdict(list)
    for i, j, a, b in rows:
        by[i].append((a, b))
        by[j].append((-a, -b))
    return {
        k: {
            "n": len(seq),
            "local": 0.6 * fmean(a for a, _ in seq),
            "overall": 0.6 * fmean(b for _, b in seq),
        }
        for k, seq in by.items()
    }


def replay(g, cal, lag, quotes):
    tape = []
    for i, w in enumerate(g["windows"]):
        history(cal, w, lag)
        t = w["origin"]
        now = quotes[t]
        if now and now["last"] >= w["issued_on"]:
            raise ValueError("unclosed session")
        last = tape[i - 12]["origin"] if i >= 12 else None
        if last and str(add_months(date.fromisoformat(t), -12)) != last:
            raise ValueError("not a full year")
        calls = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        rows = pairs(calls, now, quotes.get(last))
        moves = shifts(rows)
        cells = {}
        for k, c in w["cities"].items():
            f = predict(c["forecast_pct"]["A"], moves.get(k))
            signs = {a: direction(x) for a, x in f.items()}
            if any(bool(h) != bool(calls[k]) for h in signs.values()):
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append(
            {"origin": t, "last": last, "moves": moves, "cities": cells, "pairs": rows}
        )
    return tape


def compare(w, exclude=None):
    rows = []
    for i, j, a, b in w["pairs"]:
        if exclude in (i, j):
            continue
        x, y = (w["cities"][k] for k in (i, j))
        delta = x["observed_pct"] - y["observed_pct"]
        residual = delta - (x["forecast_pct"]["A"] - y["forecast_pct"]["A"])
        rows.append((a, b, (delta, residual, x["observed_sign"] - y["observed_sign"])))

    def average(group):
        if group:
            return [fmean(xs) for xs in zip(*group, strict=True)]
        return None

    diff = [[v * (a - b) for v in x] for a, b, x in rows]
    flipped = [[a * v for v in x] for a, b, x in rows if a != b]
    return {
        "n": len(rows),
        "flips": len(flipped),
        "current": average([[v * a for v in x] for a, b, x in rows]),
        "old": average([[v * b for v in x] for a, b, x in rows]),
        "difference": average(diff),
        "flipped": average(flipped),
    }


def mechanism(tape):
    months = {w["origin"]: compare(w) for w in tape}
    late = [w for w in tape if w["origin"] >= "2022-01"]
    cities = sorted({k for w in late for i, j, _, _ in w["pairs"] for k in (i, j)})
    removed = {k: [compare(w, k) for w in late] for k in cities}
    groups = {
        "all": list(months.values()),
        "late": [months[w["origin"]] for w in late],
        "others": removed["北京"],
    }
    stats = {
        key: {
            tag: interval([r[tag] for r in seq])
            for tag in ("current", "old", "difference", "flipped")
        }
        for key, seq in groups.items()
    }
    leave = {k: interval([r["difference"] for r in seq]) for k, seq in removed.items()}
    ok = all(
        not v["difference"]["empty"] and min(v["difference"]["ci"][0]) > 0
        for v in stats.values()
    )
    return {"months": months, "stats": stats, "leave": leave, "ok": ok}
