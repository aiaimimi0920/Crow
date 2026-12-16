"""Require the same cities to sustain a direction across overlapping quarters."""

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_gtvlocal import majority, signs
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def streak(values):
    windows = [signs(values[j : j + 3]) for j in range(len(values) - 2)]
    return tuple(
        first if all(x == first for x in rest) else 0
        for first, *rest in zip(*windows, strict=True)
    )


def options(cal, w, groups, m, size):
    months = [add_months(m, i) for i in range(-size, 0)]
    if not all(d in cal for d in months):
        return {}
    if any(str(cal[d][0]) > w["issued_on"] for d in months):
        raise ValueError("late price")
    prices = [cal[d][1] for d in months]
    ticks = {
        k: [p[k] for p in prices] for k in set.intersection(*(set(p) for p in prices))
    }
    votes = {k: streak(v) for k, v in ticks.items()}
    sides = {key: majority(groups[key], votes) for key in ("market16", "other48")}
    out = {}
    for k, c in w["cities"].items():
        s = -c["forecast_sign"]["A"]
        if not s or k not in votes or k not in cal[m][1]:
            continue
        peers = sides["market16" if k in groups["other48"] else "other48"]
        total = signs(ticks[k] + [cal[m][1][k]])
        if s == votes[k][0] == -peers[0] == total[0]:
            out[k] = s == votes[k][1] == -peers[1] == total[1]
    return out


def replay(g, cal, stage):
    tape = []
    previous = {}
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        if tape and (
            str(add_months(date.fromisoformat(tape[-1]["origin"]), 1)) != w["origin"]
            or tape[-1]["issued_on"] >= w["issued_on"]
        ):
            raise ValueError("nonconsecutive issues")
        long = options(cal, w, g["groups"], m, 5)
        short = options(cal, w, g["groups"], m, 3)
        rows = {}
        current = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        for k, h in current.items():
            first = previous.get(k, 0) * h < 0
            flags = ""
            if k in long:
                flags = "B" if not first else "PBC" if long[k] else "PB"
            if first and k in short:
                flags += "D"
            if flags:
                rows[k] = {"actions": flags}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
        previous = current
    return tape


def total(rows):
    return [len(rows), sum(r["net"] for r in rows)]


def compare(ledger, prior, months):
    out = {}
    for arm in "PBCD":
        rows = [r for r in ledger if arm in r["actions"]]
        changes = dict.fromkeys(months, 0)
        for r in rows:
            changes[r["origin"]] += r["net"]
        values = list(changes.values())
        out[arm] = {
            "outside_bj": total([r for r in rows if r["city"] != "北京"]),
            "outside_2022": total([r for r in rows if r["origin"][:4] != "2022"]),
            "drop_six": sum(values)
            - max(sum(values[j : j + 6]) for j in range(len(values) - 5)),
        }

    def primary(items):
        return {(r["origin"], r["city"]): r for r in items if "P" in r["actions"]}

    a, b = primary(ledger), primary(prior)
    shared = a.keys() & b.keys()
    if any(a[k]["h"] != b[k]["h"] or a[k]["net"] != b[k]["net"] for k in shared):
        raise ValueError("conflicting reversal")
    out.update(
        common=total([a[k] for k in shared]),
        only_new=total([a[k] for k in a.keys() - shared]),
        only_old=total([b[k] for k in b.keys() - shared]),
    )
    return out


def earliest(results, key):
    rows = sorted(
        ((stage, r) for stage, z in results.items() for r in z["audit"][key]["ledger"]),
        key=lambda pair: pair[1]["issued"],
    )
    out = {}
    for arm in "PBCD":
        first = {}
        for stage, r in rows:
            if arm in r["actions"]:
                t = date.fromisoformat(r["origin"])
                m = add_months(t, -2 if stage == "initial" else -1)
                first.setdefault((str(m)[:7], r["city"]), r)
        out[arm] = total(list(first.values()))
    return out
