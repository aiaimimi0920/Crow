"""Separate city selection from shared shrinkage on fixed upward forecasts."""

from itertools import groupby, product
from math import fsum

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_flatfill import history
from .city_resale_pathmix import interval
from .city_resale_pathquota import folds

GROUPS = ("primary", "other48", "market16")


def allocate(calls, risk):
    ordered = sorted(calls, key=calls.get)
    probabilities = sorted((risk[k]["P"] for k in ordered), reverse=True)
    if len({risk[k]["d"] for k in ordered}) != 1:
        raise ValueError("unmatched historical rate")
    avg = fsum(probabilities) / len(ordered)
    pos = 0
    out = {}
    for value, items in groupby(ordered, key=calls.get):
        ids = list(items)
        end = pos + len(ids)
        alt = fsum(probabilities[pos:end]) / len(ids)
        pos = end
        for k in ids:
            p = {"P": risk[k]["P"], "B": risk[k]["d"], "C": avg, "D": alt}
            if any(not 0 <= v <= 1 for v in p.values()):
                raise ValueError("invalid probability")
            pred = {a: value * (1 - 1.5 * v) for a, v in p.items()}
            if direction(value) != 1 or any(direction(x) != 1 for x in pred.values()):
                raise ValueError("not a magnitude-only contrast")
            out[k] = (p, pred)
    return out


def compare(w, ids, raw):
    calls = {k: w["cities"][k]["forecast_pct"]["A"] for k in ids}
    picked = allocate(calls, {k: raw[k]["scores"] for k in ids})
    losses = {}
    actual = {}
    for k, (p, pred) in picked.items():
        cell = w["cities"][k]
        y = actual[k] = int(cell["observed_sign"] < 0)
        err = {
            a: abs(v - cell["observed_pct"]) for a, v in dict(pred, A=calls[k]).items()
        }
        losses[k] = {
            **{"mae_" + a: err[a] - err["P"] for a in "ABCD"},
            **{"brier_" + a: (p[a] - y) ** 2 - (p["P"] - y) ** 2 for a in "BCD"},
        }
    pairs = []
    for i, j in product(ids, repeat=2):
        if actual[i] > actual[j]:

            def win(x, y):
                return 1 if x > y else 0 if x < y else 0.5

            pairs.append(
                (win(picked[i][0]["P"], picked[j][0]["P"]), win(calls[j], calls[i]))
            )
    return picked, losses, pairs


def summarize(months):
    result = {}
    for key in ("mae_A", "mae_B", "mae_C", "mae_D", "brier_B", "brier_C", "brier_D"):
        calendar = [[row[key] for row in month] for month in months]
        count = sum(map(len, calendar))
        result[key] = {
            "gain": fsum(map(fsum, calendar)) / count if count else None,
            "interval": {str(n): interval(calendar, n) for n in (12, 24)},
        }
    return result


def group(seq, keys, plans, raw):
    months, pairs, tape = [], [], []
    for w in seq:
        refs = raw.get(w["origin"], {})
        updates, diff, ranking = {}, {}, []
        for held, _ in plans.values():
            ids = sorted(set(held).intersection(keys, refs))
            if ids:
                selected, loss, wins = compare(w, ids, refs)
                updates.update(selected)
                diff.update(loss)
                ranking.extend(wins)
        if set(updates) != set(keys).intersection(refs):
            raise ValueError("unassigned score")
        cells = []
        for k in keys:
            c = w["cities"][k]
            a = c["forecast_pct"]["A"]
            forecasts = updates[k][1] if k in updates else dict.fromkeys("PBCD", a)
            cells.append(
                {
                    "forecast_pct": dict(forecasts, A=a),
                    "forecast_sign": dict.fromkeys("APBCD", direction(a)),
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
            )
        tape.append(cells)
        months.append(list(diff.values()))
        pairs.append(ranking)
    if any(months[:-156]):
        raise ValueError("score before common period")
    out = {}
    for tag, rows in (("all", tape), ("recent", tape[-70:])):
        cells = [c for m in rows for c in m]
        out[tag] = {a: scores(cells, a) for a in "APBCD"}
    n = sum(map(len, pairs))
    out["pairs"] = {
        "n": n,
        "months": sum(bool(r) for r in pairs),
        **{
            a: fsum(p[j] for m in pairs for p in m) / n if n else None
            for j, a in enumerate(("P", "small"))
        },
    }
    out["scored"] = sum(map(len, months))
    out["contrast"] = summarize(months[-156:])
    return out


def replay(g, parent, cal, lag):
    plans = folds(g["groups"])
    seq = g["windows"]
    for w in seq:
        history(cal, w, lag)
    if len(seq) != 175 or not set(parent["rows"]).issubset({w["origin"] for w in seq}):
        raise ValueError("calendar mismatch")
    results = {}
    checks = {"independent": False, "direction_gain": False}
    for key in GROUPS:
        rows = seq if key == "primary" else seq[19:]
        z = results[key] = group(rows, g["groups"][key], plans, parent["rows"])
        if z["scored"] != parent["risk"][key]["P"]["n"]:
            raise ValueError("different scored rows")
        ok = True
        for tag in ("all", "recent"):
            stats = z[tag]
            if stats["A"] != parent["results"][key][tag]["scores"]["A"]:
                raise ValueError("different baseline")
            ok &= all(stats["P"]["mae_pp"] < stats[a]["mae_pp"] for a in "ABCD")
        checks[key] = ok and all(
            interval["bounds"] is not None and interval["bounds"][0] > 0
            for row in z["contrast"].values()
            for interval in row["interval"].values()
        )
    return {"results": results, "checks": checks}
