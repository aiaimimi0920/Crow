"""Separate changes in the market overlay from fresh local moves."""

from __future__ import annotations

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_pmi_once import STAGES, prices
from .run_city_early_cross import cold


def market(panel: dict, peers: dict) -> dict:
    result = {}
    for s in STAGES:
        windows = []
        for w in panel["primary"][s]["windows"]:
            m = date.fromisoformat(w["reference_month"] + "-01")
            row = peers[m]
            other = row["ticks"]
            if not other or other.keys() & (set(w["cities"]) | set(HOLDOUT_CITIES)):
                raise ValueError("invalid comparison cities")
            if row["public_by_day"] > w["issued_on"]:
                raise ValueError("unpublished market")
            counts = Counter(direction(v[0] - 1000) for v in other.values())
            batch = {}
            for k, c in w["cities"].items():
                n = c["forecast_pct"]["N"]
                side = direction(n)
                oppose = side != 0 and counts[-side] * 3 >= 2 * len(other)
                batch[k] = {**c, "forecast_pct": {"N": -n / 2 if oppose else n, "U": n}}
            windows.append({**w, "cities": batch})
        result[s] = {"windows": windows}
    return {"primary": result}


def phase(side: int, prior: int, current: int) -> str:
    if current != side:
        return "unsupported"
    return "return" if prior == side else "fresh"


def project(index: dict, cal: dict) -> list:
    rows = []
    previous = None
    for t, w in index.items():
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            d = c["forecast_pct"]["D"]
            state = None
            if c["local"]:
                if not previous or add_months(m, -3) < min(cal):
                    raise ValueError("missing previous local call")
                before = prices(cal, add_months(m, -1), k, 3, previous)
                now = prices(cal, m, k, 3, w["issued_on"])
                state = phase(
                    direction(n), direction(cold(before)), direction(cold(now))
                )
            p = {
                "N": n,
                "U": c["forecast_pct"]["U"],
                "D": d,
                "B": -n / 2 if state == "return" else n,
                "P": d if state == "return" else n,
                "L": -n / 2 if state else n,
            }
            cells[k] = {
                **c,
                "phase": state,
                "forecast_pct": p,
                "forecast_sign": {a: direction(q) for a, q in p.items()},
            }
        rows.append({"origin": t, "cities": cells})
        previous = w["issued_on"]
    return rows


def breakdown(rows: list, index: dict, local: dict) -> dict:
    phases = {}
    overlap = {}
    early = {}
    events = []
    for w in rows:
        t = w["origin"]
        info = index[t]
        vote = "active" if info["active"] else "quiet" if info["visible"] else "unknown"
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            y = c["observed_sign"]
            net = int(y == -f["N"]) - int(y == f["N"])
            if c["phase"]:
                g = phases.setdefault(c["phase"], {}).setdefault(vote, Counter())
                g["n"] += 1
                g["net"] += net
                if t[:7] < "2018-07":
                    u = early.setdefault(t, Counter())
                    u["n"] += 1
                    u["net"] += net
            ref = local[t]["cities"][k]
            if abs(ref["observed_pct"] - c["observed_pct"]) > 1e-7:
                raise ValueError("unmatched transfer label")
            h = ref["forecast_sign"]
            main = f["D"] != f["N"]
            simple = h["D"] != h["N"]
            if not (main or simple):
                continue
            if main and simple and f["N"] != h["N"]:
                raise ValueError("opposite warnings under the same slope")
            key = "both" if main and simple else "main" if main else "cold"
            side = f["N"] if main else h["N"]
            gain = int(y == -side) - int(y == side)
            v = overlap.setdefault(key, Counter())
            v["n"] += 1
            v["net"] += gain
            events.append(
                {"origin": t, "city": k, "group": key, "net": gain, "phase": c["phase"]}
            )
    return {"phases": phases, "overlap": overlap, "events": events, "early": early}
