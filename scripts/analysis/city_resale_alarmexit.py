"""Stop a two-warning extension at the first confirming price print."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def exit_flags(path, h):
    signed = [(v - 1000) * h for v in path]
    return (
        ("P" if max(signed) <= 0 else "")
        + ("B" if signed[-1] <= 0 else "")
        + ("C" if max(signed) < 0 else "")
        + ("D" if len(path) == 1 else "")
    )


def replay(g, cal, stage, prior, source):
    tape = []
    lag = 2 if stage == "initial" else 1
    for w in g["windows"]:
        end = history(cal, w, lag)[-1]
        rows = {}
        for k, r in prior.get(w["origin"], {}).items():
            if source not in r["actions"]:
                continue
            start, n, h = r["starts"][source]
            m = date.fromisoformat(start + "-01")
            if not (
                1 <= n <= lag
                and add_months(m, n - lag) == end
                and w["cities"][k]["forecast_sign"]["A"] == -h
            ):
                raise ValueError("unmatched extension")
            path = [cal[add_months(end, j)][1][k] for j in range(1 - n, 1)]
            if path[-1] != r["tick"]:
                raise ValueError("wrong price print")
            rows[k] = {
                "start": start,
                "end": str(end)[:7],
                "path": path,
                "actions": exit_flags(path, h),
            }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def grouped(rows):
    net = Counter()
    for r in rows:
        net[r["start"]] += r["net"]
    return {
        **outcomes(rows),
        "starts": dict(net),
        "drop_start": sum(net.values()) - max([0, *net.values()]),
    }


def summarize(z):
    for tag, q in z["signal"].items():
        ledger = z["audit"][tag]["ledger"]
        for a in "PBCD":
            q[a] = grouped([r for r in ledger if a in r["actions"]])


def first_print(results):
    out = {}
    for tag in results["initial"]["signal"]:
        events = [
            r
            for z in results.values()
            for r in z["audit"][tag]["ledger"]
            if "P" in r["actions"]
        ]
        first = {}
        repeats = []
        for r in sorted(events, key=lambda q: q["issued"]):
            key = r["end"], r["city"]
            if key in first:
                if (
                    r["issued"] <= first[key]["issued"]
                    or r["path"][-1] != first[key]["path"][-1]
                ):
                    raise ValueError("wrong same-print comparison")
                repeats.append(r)
            else:
                first[key] = r
        out[tag] = {"first": grouped(list(first.values())), "repeat": outcomes(repeats)}
    return out
