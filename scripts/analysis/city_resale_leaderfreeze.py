"""Hold peers or the focal city fixed at their earlier published levels."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = "LPFRSQDH"
PAIRS = tuple(a + "-B" for a in ARMS) + tuple("P-" + a for a in "NJKLFRSQ")


def margin(city, local, peers):
    y, d = local[:2]
    edges = {k: max(y - v[0] - 1, d - v[1] - 2) for k, v in peers.items() if k != city}
    if not edges or city not in peers:
        raise ValueError("missing comparison pool")
    low = min(edges.values())
    return {
        "margin": low,
        "nearest": sorted(k for k, v in edges.items() if v == low),
        "blocked_by": sorted(k for k, v in edges.items() if v <= 0),
    }


def freeze(series, month, at, city):
    dates = [add_months(month, -n) for n in (0, 3, 6)]
    releases = [series[m][0] for m in dates]
    if max(releases) > at:
        raise ValueError("unpublished peer prices")
    now, old, half = [series[m][1] for m in dates]
    if not now.keys() == old.keys() == half.keys():
        raise ValueError("different comparison pool")
    a, b = now[city], old[city]
    trials = {
        "L": margin(city, a, now),
        "P": margin(city, a, old),
        "F": margin(city, b, now),
        "R": margin(city, b, old),
        "Q": margin(city, a, half),
    }
    if trials["L"]["margin"] <= 0:
        raise ValueError("lost original lead")
    flags = {k: v["margin"] > 0 for k, v in trials.items()}
    flags["S"] = a[0] - b[0] > 1 or a[1] - b[1] > 2
    flags["D"] = flags["P"] and not flags["F"]
    return {
        "reference": str(month)[:7],
        "releases": releases,
        "current": list(a[:2]),
        "earlier": list(b[:2]),
        "comparison": trials,
        "flags": "".join(k for k in ARMS if flags.get(k)),
    }


def predictions(b, flags):
    if b >= 0 or "L" not in flags:
        raise ValueError("not an upward override")
    p = {k: -b / 2 if k in flags else b for k in ARMS}
    p["H"] = p["P"] if "P" in flags else b / 2
    return p


def replay(rows, series):
    out, tape = [], []
    for w in rows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            b = f["B"]
            values = dict.fromkeys(ARMS, b)
            if f["L"] != b:
                x = freeze(series, m, w["issued_on"], k)
                values = predictions(b, x["flags"])
                if values["L"] != f["L"]:
                    raise ValueError("different L")
                tape.append(
                    {"city": k, "origin": w["origin"], "truth": c["observed_sign"], **x}
                )
            cells[k] = project(c, {**values, **{a: f[a] for a in "BNJK"}})
        out.append({**w, "cities": cells})
    return out, tape


def episodes(tape, arm):
    groups = []
    for e in sorted(tape, key=lambda x: (x["city"], x["origin"])):
        if arm not in e["flags"]:
            continue
        t = e["origin"][:7]
        if (
            not groups
            or groups[-1]["city"] != e["city"]
            or date.fromisoformat(t + "-01")
            >= add_months(date.fromisoformat(groups[-1]["last"] + "-01"), 6)
        ):
            groups.append({"city": e["city"], "first": t, "n": 0, "net": 0})
        g = groups[-1]
        g.update(last=t, n=g["n"] + 1, net=g["net"] + e["truth"])
    return groups


def breakdown(tape):
    groups = {}
    for code in ("11", "10", "01", "00"):
        counts = Counter(
            e["truth"]
            for e in tape
            if "".join(str(int(a in e["flags"])) for a in "PF") == code
        )
        groups[code] = {"gained": counts[1], "lost": counts[-1], "flat": counts[0]}
    return groups


def without_pair(seq):
    cells = [
        c for w in seq for k, c in w["cities"].items() if k not in ("北京", "深圳")
    ]
    return {a + "-B": paired(cells, a, "B") for a in "PL"}
