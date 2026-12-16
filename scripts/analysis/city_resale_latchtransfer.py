"""Learn only from mature dated warning episodes in a fixed donor panel."""

from datetime import date
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def eligible(r):
    return r["full"] == -1 and r["tick"] >= 0


def settle(cal, month, end, issue):
    ms = [add_months(month, i) for i in range(1, 7)]
    if ms[-1] >= end or any(cal[m][0] >= issue for m in ms):
        return None
    return ms


def lesson(cal, months, rows, key):
    values = []
    for k, r in rows.items():
        f = r[key]
        if f <= 0 or (key == "A" and r["L"] <= 0):
            continue
        diff = prod(cal[m][1][k] for m in months) - 1000**6
        y = diff / 10**16
        flip = abs(y + f / 2)
        values.append(
            [int(diff < 0) - int(diff > 0), abs(y - f) - flip, abs(y - f / 2) - flip]
        )
    if not values:
        return None
    return {"n": len(values), "mean": [mean(v) for v in zip(*values, strict=True)]}


def prefix(cal, archive, key, k, end, issue):
    results = {}
    resume = None
    for m, source in archive:
        if resume and m < resume:
            continue
        ms = settle(cal, m, end, issue)
        if not ms:
            continue
        batch = lesson(cal, ms, {j: r for j, r in source.items() if j != k}, key)
        if batch:
            results[str(m)[:7]] = batch
            resume = add_months(m, 6)
    return results


def accepts(batches, strict):
    if not batches:
        return False
    return all(
        (min(col) if strict else mean(col)) > 0
        for col in zip(*(q["mean"] for q in batches.values()), strict=True)
    )


def transfer(simple, history_t, history_a, strict):
    s = accepts(history_t, strict)
    full = accepts(history_a, strict)
    return (
        ("P" if simple and s else "")
        + ("B" if simple and s and len(history_t) >= 2 else "")
        + ("C" if s else "")
        + ("D" if (s if simple else full) else "")
    )


def combine(previous, now, ungated):
    return (
        ("P" if previous or now else "")
        + ("B" if previous else "")
        + ("C" if now else "")
        + ("D" if ungated or previous else "")
    )


def replay(g, cal, stage, signals, alarms):
    archive = []
    tapes = {key: [] for key in ("transfer", "strict", "joint")}
    donors = set(g["groups"]["donors"])
    if len(donors) != 36 or donors & set(
        g["groups"]["primary"] + g["groups"]["external"] + g["groups"]["market16"]
    ):
        raise ValueError("unexpected donors")
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        issue = date.fromisoformat(w["issued_on"])
        t = w["origin"]
        candidates = {k: r for k, r in signals.get(t, {}).items() if eligible(r)}
        prior = {k for k, r in alarms.get(t, {}).items() if "P" in r["actions"]}
        entries = {key: {} for key in tapes}
        for k in sorted(prior | candidates.keys()):
            old = k in prior
            simple = k in g["groups"]["market16"]
            latch = k in candidates and "B" in candidates[k]["actions"]
            now = False
            if latch:
                lessons = {a: prefix(cal, archive, a, k, end, issue) for a in "TA"}
                for name in ("transfer", "strict"):
                    flags = transfer(
                        simple, lessons["T"], lessons["A"], name == "strict"
                    )
                    entries[name][k] = {"actions": flags, "lessons": lessons}
                now = "P" in entries["transfer"][k]["actions"]
            if old or (latch and simple):
                entries["joint"][k] = {"actions": combine(old, now, latch and simple)}
        add = {k: r for k, r in candidates.items() if k in donors}
        if add:
            archive.append((date.fromisoformat(t).replace(day=1), add))
        for key, rows in entries.items():
            tapes[key].append(
                {
                    **{x: w[x] for x in CLOCK},
                    "rows": rows,
                    "cities": {
                        k: apply(c, rows.get(k)) for k, c in w["cities"].items()
                    },
                }
            )
    return tapes


def summarize(z):
    for tag, q in z["signal"].items():
        rows = z["audit"][tag]["ledger"]
        for a in "PBCD":
            used = [r for r in rows if a in r["actions"]]
            q[a] = outcomes(
                [r for r in used if r["origin"][:4] not in ("2014", "2021", "2023")]
            )
        q["added"] = outcomes(
            [r for r in rows if "P" in r["actions"] and "B" not in r["actions"]]
        )
        q["overlap"] = outcomes(
            [r for r in rows if "B" in r["actions"] and "C" in r["actions"]]
        )


def earliest(panel, results):
    out = {}
    for tag in results["initial"]["signal"]:
        first = {}
        for s, z in results.items():
            ref = {w["origin"]: w["reference_month"] for w in panel[s]["windows"]}
            for r in z["audit"][tag]["ledger"]:
                if "P" not in r["actions"]:
                    continue
                key = r["city"], ref[r["origin"]]
                if key not in first or r["issued"] < first[key]["issued"]:
                    first[key] = r
        out[tag] = outcomes(list(first.values()))
    return out
