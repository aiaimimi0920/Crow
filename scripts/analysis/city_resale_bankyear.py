"""Compare seasonally aligned annual loan growth without filling missing months."""

from datetime import date, timedelta
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_beijing_credit import CUTS
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def annual(x, y, z):
    # Twice the printed balances: inclusive last-place intervals.
    a, b, c = 2 * x, 2 * y, 2 * z
    faster = (a - 1) * (c - 1) > (b + 1) ** 2
    slower = (a + 1) * (c + 1) < (b - 1) ** 2
    delta = x - 2 * y + z
    return [int(faster) - int(slower), int(delta > 2) - int(delta < -2)]


def evidence(series, at, city, delay):
    days = timedelta(days=delay)
    visible = {m: r for m, r in series.items() if r[0] + days < at}
    if not visible:
        return {"state": "unavailable"}
    end = max(visible)
    result = {"month": str(end)[:7]}
    if end < add_months(at.replace(day=1), -2):
        return {**result, "state": "stale"}
    cuts = CUTS if city == "北京" else CUTS[:-1]
    for key, lags in (("annual", (0, 12, 24)), ("quarter", (0, 3, 12, 15))):
        months = [add_months(end, -j) for j in lags]
        if any(months[-1] < cut <= end for cut in cuts):
            result[key] = {"state": "break"}
            continue
        if not all(m in visible for m in months):
            result[key] = {"state": "missing"}
            continue
        values = [visible[m][1] for m in months]
        if key == "annual":
            votes = annual(*values)
        else:
            x, y, z, v = values
            change = x - y - z + v
            votes = [int(change > 2) - int(change < -2)]
        result[key] = {
            "state": "ready",
            "votes": votes,
            "values": values,
            "latest": str(max(visible[m][0] for m in months) + days),
            "suspect": city == "武汉"
            and any("2021-04" <= str(m)[:7] <= "2021-08" for m in months),
        }
    return {**result, "state": "current"}


def flags(info, h):
    b, c = info.get("annual", {}).get("votes", [0, 0])
    d = info.get("quarter", {}).get("votes", [0])[0]
    return (
        ("P" if b == c == -h else "")
        + ("B" if b == -h else "")
        + ("C" if c == -h else "")
        + ("D" if d == -h else "")
    )


def replay(g, cal, stage, banks, delay):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        for k, series in banks.items():
            if k not in w["cities"]:
                continue
            h = w["cities"][k]["forecast_sign"]["A"]
            if h * (cal[m][1][k] - 1000) <= 0:
                continue
            info = evidence(series, date.fromisoformat(w["issued_on"]), k, delay)
            rows[k] = {**info, "actions": flags(info, h)}
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def outcomes(events):
    return {
        "n": len(events),
        "rescued": sum(r["net"] == 1 for r in events),
        "harmed": sum(r["net"] == -1 for r in events),
        "net": sum(r["net"] for r in events),
        "delta": fsum(r["delta"] for r in events),
    }


def summarize(z):
    for group, signal in z["signal"].items():
        rows = z["audit"][group]["ledger"]
        for k in sorted({r["city"] for r in rows}):
            local = [r for r in rows if r["city"] == k]
            audit = signal.setdefault("cities", {})[k] = {}
            for term in ("annual", "quarter"):

                def state(r, term=term):
                    return r.get(term, {}).get("state", r["state"])

                audit[term] = {
                    s: [
                        sum(state(r) == s and r["net"] == v for r in local)
                        for v in (1, -1, 0)
                    ]
                    for s in sorted({state(r) for r in local})
                }
            for arm in "PBCD":
                events = [r for r in local if arm in r["actions"]]
                first = {r["month"]: r for r in reversed(events)}
                audit[arm] = {
                    **outcomes(events),
                    "unique": outcomes(list(first.values())),
                }
        active = [r for r in rows if "P" in r["actions"]]
        clean = [r for r in active if not r["annual"]["suspect"]]
        signal["clean"] = outcomes(clean)
        signal["outside"] = outcomes(
            [r for r in clean if not "2021-01" <= r["origin"][:7] <= "2021-11"]
        )
