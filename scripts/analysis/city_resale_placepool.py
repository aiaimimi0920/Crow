"""Distinguish directional corrections from ordinary within-region smoothing."""

from collections import Counter, defaultdict
from itertools import combinations
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_centres import ROSTER
from .city_resale_chainbias import audit, differences, paired, predict
from .city_resale_depositcurve import available
from .city_resale_flatfill import history
from .city_resale_origintrace import clean
from .city_resale_placegap import corrections


def smooth(calls, regions, roster):
    result = defaultdict(dict)
    for group in regions.values():
        edges = defaultdict(list)
        for k, r in combinations(sorted(group), 2):
            h = direction(calls[k]) * direction(calls[r])
            if not h:
                continue
            edges["U"].append((k, r))
            if (k in roster) != (r in roster):
                edges["local"].append((k, r))
                edges["overall" if h > 0 else "R"].append((k, r))
        for mode, seq in edges.items():
            for k, v in corrections(seq, calls, calls).items():
                result[k][mode] = v["overall"]
    return dict(result)


def replay(g, cal, lag, regions, frozen):
    seq = []
    for w in g["windows"]:
        t = w["origin"]
        m = history(cal, w, lag)[-1]
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        deltas = {}
        if t >= "2013-05":
            months = [add_months(m, i) for i in range(-5, 1)]
            if available(cal, months, w["issued_on"], calls) == calls.keys():
                deltas = smooth(calls, regions, ROSTER)
        for k, d in frozen.get(t, [None, {}])[1].items():
            if "overall" not in deltas.get(k, {}):
                raise ValueError("unmatched same-direction pair")
            deltas[k]["S"] = d["overall"]
        cells = {}
        for k, a in calls.items():
            delta = deltas.get(k, {})
            values = predict(
                a, {"local": delta.get("local", 0), "overall": delta.get("overall", 0)}
            )
            values.update({b: a + delta.get(b, 0) for b in "SRU"})
            signs = {b: direction(x) for b, x in values.items()}
            if (
                signs["S"] != signs["A"]
                or signs["D"] != signs["A"]
                or any(bool(v) != bool(signs["A"]) for v in signs.values())
            ):
                raise ValueError(
                    "smoothing changed participation or same-side direction"
                )
            c = w["cities"][k]
            cells[k] = {
                "forecast_pct": values,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        seq.append(
            {
                "origin": t,
                "cities": cells,
                "moves": {k: v for k, v in deltas.items() if "local" in v},
                "deltas": deltas,
            }
        )
    return seq


def summarize(seq, keys):
    cells = [w["cities"][k] for w in seq for k in keys]
    wrong = [c for c in cells if c["forecast_sign"]["A"] != c["observed_sign"]]
    flips = {}
    for b in "PDRSU":
        changes = Counter()
        for c in cells:
            if c["forecast_sign"][b] != c["forecast_sign"]["A"]:
                changes[["lost", "flat", "saved"][1 + differences(c, b, "A")[0]]] += 1
        flips[b] = dict(changes)
    return {
        "n": len(cells),
        "scores": {b: scores(cells, b) for b in "APDRSU"},
        "wrong_delta": {
            b: -fsum(differences(c, b, "A")[1] for c in wrong) for b in "PDRSU"
        },
        "flips": flips,
    }


def evaluate(seq, keys, prior):
    z = audit(seq, keys)
    checks = z["comparisons"] = {
        "all": summarize(seq, keys),
        "recent": summarize(seq[-70:], keys),
        "outside": summarize([w for w in seq if clean(w["origin"])], keys),
        "no_beijing": summarize(seq, [k for k in keys if k != "北京"]),
        "omit": summarize(
            [w for w in seq if not "2014-12" <= w["origin"][:7] <= "2016-04"], keys
        ),
        "late": summarize([w for w in seq if w["origin"] >= "2019-10"], keys),
    }
    for part in ("all", "recent", "outside", "no_beijing"):
        if checks[part]["scores"]["S"] != prior[part]["scores"]["D"]:
            raise ValueError("original paired smoothing changed")
    pairs = z["pairs"]
    pairs.update(
        {a + b: paired(seq, keys, a, b) for a, b in ("SA", "RA", "UA", "SD", "PU")}
    )
    z["direction_ok"] &= min(*pairs["PU"]["ci"][0], pairs["PU"]["drop_year"]) > 0
    size = min(pairs[k]["ci"][0][1] for k in ("SA", "SD")) > 0
    for v in checks.values():
        q = v["scores"]
        z["direction_ok"] &= (
            q["P"]["hits"] >= q["U"]["hits"] and q["P"]["mae_pp"] <= q["U"]["mae_pp"]
        )
        size &= q["S"]["mae_pp"] <= min(q[k]["mae_pp"] for k in "AD") and v[
            "wrong_delta"
        ]["S"] <= min(0, v["wrong_delta"]["D"])
    z["smoothing_ok"] = size
    return z
