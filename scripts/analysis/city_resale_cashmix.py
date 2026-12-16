"""Local changes in current-account shares, gated before scoring."""

from collections import Counter
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_reversal_metrics import paired

ARMS = "SEHDLP"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N")
BREAKS = {"北京": ("2023-01", "2025-01", "2026-03"), "青岛": ("2023-01",)}


def window(city, records, origin, issued):
    t = date.fromisoformat(origin)

    def visible(m):
        r = records.get(m)
        return bool(r and r["public_by_day"] and r["public_by_day"] < issued)

    for lag in (1, 2):
        end = add_months(t, -lag)
        e = str(end)[:7]
        if visible(e):
            break
    else:
        return None, "stale", []
    months = [str(add_months(end, j))[:7] for j in range(-5, 1)]
    if any(months[0] < b <= e for b in BREAKS[city]):
        return e, "break", []
    if not all(map(visible, months)):
        return e, "history", []
    return e, "available", [records[m]["balances"] for m in months]


def change(before, after, offset):
    def share(v, j):
        return Fraction(2 * v[offset + 1] + j, 2 * v[offset] - j)

    return share(after, -1) - share(before, 1), share(after, 1) - share(before, -1)


def flags(values):
    parts = []
    for before, after in zip(values[:3], values[3:], strict=True):
        low, high = change(before, after, 3)
        hlow, hhigh = change(before, after, 0)
        parts.append(
            {"E": low > 0, "H": hlow > 0, "D": low > hhigh, "P": high < min(0, hlow)}
        )
    votes = {a: all(p[a] for p in parts) for a in "EHDP"}
    votes["S"] = votes["E"] and votes["D"]
    votes["L"] = parts[-1]["E"] and parts[-1]["D"]
    return "".join(a for a in ARMS if votes[a])


def replay(rows, series):
    seq = []
    for w in rows:
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            calls = dict.fromkeys(ARMS, f["K"])
            evidence = None
            if k in series:
                m, status, data = window(k, series[k], w["origin"], w["issued_on"])
                signals = flags(data) if data else ""
                evidence = [m, status, signals]
                if c["forecast_sign"]["K"] < 0:
                    calls.update(dict.fromkeys(signals, -f["K"] / 2))
            cells[k] = {**project(c, {**f, **calls}), "cash": evidence}
        seq.append({**w, "cities": cells})
    return seq


def audit(rows, city):
    cells = [w["cities"][city] for w in rows]
    ledger = [
        [
            w["origin"],
            w["issued_on"],
            *c["cash"],
            c["forecast_sign"]["K"],
            c["observed_sign"],
        ]
        for w, c in zip(rows, cells, strict=True)
    ]
    use = [c for c in cells if c["cash"][1] == "available"]
    down = [c for c in use if c["forecast_sign"]["K"] < 0]
    return {
        "ledger": ledger,
        "counts": Counter(c["cash"][1] for c in cells),
        "down": len(down),
        "missed_rises": sum(c["observed_sign"] > 0 for c in down),
        "all_missed_rises": sum(
            c["forecast_sign"]["K"] < 0 < c["observed_sign"] for c in cells
        ),
        "usable": {a: paired(use, a, "K") for a in ARMS},
        "before_tail": paired(cells[:-5], "S", "K"),
    }


def evaluate(rows, prior, key):
    out = {}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][a] != prior[tag]["scores"][a] for a in "KN"):
            raise ValueError("different same-origin controls")
        z["audit"] = {k: audit(batch, k) for k in BREAKS if k in batch[0]["cities"]}
        out[tag] = z
        gates[tag] = all(
            z["pairs"][p]["net"] > 0 and z["pairs"][p]["mae_delta_pp"] <= 0
            for p in ("S-N", "S-K")
        )
    z = out["all"]
    s = out["stress"] = stress(rows, "S", "K")
    if key == "joint":
        gates["both"] = all(
            min(z["audit"][k]["before_tail"]["net"], z["by_city"][k]["S-K"]["net"]) > 0
            for k in BREAKS
        )
        gates["controls"] = all(
            s["net"] > z["pairs"][a + "-K"]["net"] for a in ARMS[1:]
        )
        gates["stress"] = (
            min(s["spaced"], s["drop_two"], s["drop_city"], *s["phases"]) > 0
        )
        gates["intervals"] = all(
            v["S-K"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
        )
    return {**out, "gates": gates}
