"""Replace absolute forecast thresholds by rolling local ranks of issued magnitudes."""

from collections import deque
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_alarmquota import TAGS, cutoff, summarize
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def rank(x, past):
    return sum(int(y < x) + int(y <= x) for y in past)


def flags(old, absolute, relative):
    if old:
        return "PBCD"
    return (
        ("P" if relative else "")
        + ("C" if relative and absolute else "")
        + ("D" if absolute else "")
    )


def select(donors, w, prices, alerts, past):
    result = {k: {"actions": "PBCD", "old": True} for k in sorted(alerts)}
    for h in (-1, 1):
        pool = {}
        for k, r in w["cities"].items():
            f = r["forecast_pct"]
            if h * f["A"] > 0 and h * f["L"] > 0 and h * (prices[k] - 1000) >= 0:
                x = abs(f["A"])
                pool[k] = (x, rank(x, (batch[k] for batch in past)))
        peers = donors & pool.keys()
        scores = {k: (p, x) for k, (x, p) in pool.items()}
        for k, (x, p) in pool.items():
            raw = cutoff(pool, alerts, peers - {k})
            if raw is None:
                continue
            bound = cutoff(scores, alerts, peers - {k})
            if k not in alerts and x > raw and p > bound:
                continue
            result[k] = {
                "actions": flags(k in alerts, x <= raw, p <= bound),
                "old": k in alerts,
                "value": x,
                "raw": raw,
                "rank": p,
                "bound": bound,
            }
    return result


def replay(g, cal, stage, prior, width):
    donors = set(g["groups"]["donors"])
    past = deque(maxlen=width)
    tape = []
    start = date(2013, 5, 1)
    for i, w in enumerate(g["windows"]):
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        ref = prior.get(w["origin"], {})
        alerts = {k for k, r in ref.items() if "B" in r["actions"]}
        rows = {k: {"actions": "PBCD", "old": True} for k in sorted(alerts)}
        if i >= 19:
            if date.fromisoformat(w["origin"]).replace(day=1) != add_months(
                start, i - 19
            ) or set(w["cities"]) != set(
                g["groups"]["joint"] + g["groups"]["market16"]
            ):
                raise ValueError("unbalanced history")
            if len(past) == width:
                rows = select(donors, w, cal[end][1], alerts, past)
                if {k for k, r in rows.items() if "D" in r["actions"]} != set(ref):
                    raise ValueError("different absolute ranking")
            past.append(
                {k: abs(c["forecast_pct"]["A"]) for k, c in w["cities"].items()}
            )
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def diagnose(z, g):
    for tag in TAGS:
        q = z["signal"].setdefault(tag, {})
        rows = [r for r in z["audit"][tag]["ledger"] if not r["old"]]
        for name, windows in (
            ("all", g["windows"][0 if tag == "primary" else 19 :]),
            ("common", g["windows"][79:]),
        ):
            stats = q[name] = {}
            for arm in ("P", "C", "D", "strict", "tied"):
                subset = [r for r in rows if r["origin"] >= windows[0]["origin"]]
                if arm == "strict":
                    subset = [r for r in subset if r["rank"] < r["bound"]]
                elif arm == "tied":
                    subset = [r for r in subset if r["rank"] == r["bound"]]
                else:
                    subset = [r for r in subset if arm in r["actions"]]
                stats[arm] = summarize(
                    subset, windows[-70]["origin"], len(windows) * len(g["groups"][tag])
                )


def first(panel, results):
    out = {}
    for tag in TAGS:
        q = out[tag] = {}
        for a in "PCD":
            selected = {}
            for stage in ("revision", "initial"):
                refs = {
                    w["origin"]: w["reference_month"] for w in panel[stage]["windows"]
                }
                for r in results[stage]["audit"][tag]["ledger"]:
                    if a in r["actions"] and not r["old"]:
                        selected.setdefault((r["city"], refs[r["origin"]]), r["net"])
            q[a] = {"n": len(selected), "net": sum(selected.values())}
    return out
