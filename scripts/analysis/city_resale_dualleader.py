"""Require a visible edge over each peer, not just absence of a dominant peer."""

from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = "PLAYGHEM"
PAIRS = tuple(a + "-B" for a in ARMS) + (
    "P-N",
    "P-J",
    "P-K",
    "P-L",
    "P-A",
    "P-Y",
    "P-G",
    "M-P",
)


def compare(key, points):
    y, d = points[key]
    local = y > 1000 and d > 1
    rivals = [(y - u > 1, d - v > 2) for k, (u, v) in points.items() if key != k]
    if not rivals:
        raise ValueError("empty comparisons")
    return (
        local,
        local and all(a or b for a, b in rivals),
        local and all(a for a, _ in rivals),
        local and all(b for _, b in rivals),
    )


def prices(pair):
    resale, new = pair
    series = {}
    for m, r in sorted(resale.items()):
        n = new[m]
        if r["ticks"].keys() & set(HOLDOUT_CITIES) or len(r["ticks"]) not in (16, 52):
            raise ValueError("invalid comparison pool")
        points = {k: (x[1], x[1] - n["ticks"][k][1]) for k, x in r["ticks"].items()}
        series[m] = (
            max(r["public_by_day"], n["public_by_day"]),
            {k: (*v, *compare(k, points)) for k, v in points.items()},
        )
    return series


def watch(series, m, k, at):
    path = []
    for i in range(14):
        day = add_months(m, -i)
        if day < min(series):
            break
        published, table = series[day]
        if published > at:
            raise ValueError("unpublished prices")
        path.append(table[k])
    if len(path) < 3:
        return None
    pos, leaders, only_y, only_d = (all(p[i] for p in path[:3]) for i in range(2, 6))
    seen = len(path) == 14 and any(
        all(q[3] for q in path[i : i + 3]) for i in range(1, 12)
    )
    y, d = path[0][:2]
    exit_now = seen and d < -1 and path[3][0] - y > 1 and path[3][1] - d > 2
    return {
        "y": y,
        "d": d,
        "position": pos,
        "leader": leaders,
        "latest": path[0][3],
        "top_y": only_y,
        "top_d": only_d,
        "history": len(path) == 14,
        "prior": seen,
        "exit": exit_now,
    }


def decide(b, x):
    enter = b < 0 and x["leader"]
    leave = b > 0 and x["exit"]
    flags = {
        "P": enter,
        "L": b < 0 and x["position"],
        "A": b < 0 and x["latest"],
        "Y": b < 0 and x["top_y"],
        "G": b < 0 and x["top_d"],
        "E": leave,
        "M": enter or leave,
    }
    values = {a: -b / 2 if on else b for a, on in flags.items()}
    values["H"] = b / 2 if enter else b
    return values


def replay(rows, series, baseline):
    events = {(e["origin"], e["city"]): e for e in baseline}
    seq, tape = [], []
    for w in rows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            e = events.pop((t, k), None)
            if e and (e["issued"] != w["issued_on"] or e["j"] != f["J"]):
                raise ValueError("wrong baseline clock")
            b = e["forecast"]["B"] if e else f["J"]
            x = watch(series, m, k, w["issued_on"])
            values = dict.fromkeys(ARMS, b) if not x else decide(b, x)
            changed = "".join(a for a in ARMS if values[a] != b)
            if x and (changed or k == "北京" or x["leader"] or x["exit"]):
                tape.append(
                    {
                        "origin": t,
                        "city": k,
                        "b": b,
                        "truth": c["observed_sign"],
                        "changed": changed,
                        **x,
                    }
                )
            cells[k] = project(c, {**values, "B": b, **{a: f[a] for a in "NJK"}})
        seq.append({**w, "cities": cells})
    if events:
        raise ValueError("unmatched baseline")
    return seq, tape


def transfer(seq):
    return {
        name: paired(
            [c for w in seq for k, c in w["cities"].items() if k not in skip], "P", "B"
        )
        for name, skip in (
            ("without_bj", {"北京"}),
            ("without_bj_cd", {"北京", "成都"}),
        )
    }
