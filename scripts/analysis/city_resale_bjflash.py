"""Keep a pre-release Beijing nowcast separate from the six-month decision."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize

CITY = "北京"
PAIRS = ("F-N", "P-N", "V-N", "D-N", "T-N", "F-P", "F-V")


def signals(records, origin):
    day = date.fromisoformat(origin)
    if day.day != 12:
        raise ValueError("not a pre-release origin")
    month = str(add_months(day.replace(day=1), -1))[:7]
    votes = defaultdict(set)
    sources = []
    for r in records:
        if r["month"] == month and r["published"] < origin:
            sources.append(r["cache_id"])
            for arm, field in (("P", "price"), ("V", "volume")):
                if r[field]:
                    votes[arm].add(int(r[field]))
    p, v = [next(iter(votes[k])) if len(votes[k]) == 1 else 0 for k in "PV"]
    return {
        "month": month,
        "sources": sources,
        "votes": {k: sorted(votes[k]) for k in "PV"},
        "P": p,
        "V": v,
        "F": p if p == v else 0,
        "D": p if p * v < 0 else 0,
    }


def decide(n, ev):
    out = dict.fromkeys("NFPVDT", n)
    if ev:
        for key in "FPVD":
            if ev[key] * direction(n) < 0:
                out[key] = -n / 2
        if out["F"] != n:
            out["T"] = n / 2
    return out


def replay(windows, frozen):
    rows = []
    for w in windows:
        t = w["origin"]
        cells = {}
        for city, c in w["cities"].items():
            ev = frozen.get(t) if city == CITY else None
            cells[city] = project(c, decide(c["forecast_pct"]["N"], ev))
        rows.append({"origin": t, "cities": cells})
    return rows


def diagnostic(seq, paired):
    out = {}
    for key in "PVFD":
        rows = [r for r in seq if r[key] and (not paired or r["P"] * r["V"])]
        out[key] = {
            "n": len(rows),
            "against": sum(r[key] * r["initial"] < 0 for r in rows),
            "rescued": sum(
                r[key] * r["initial"] < 0 and r[key] == r["truth"] for r in rows
            ),
            "spoiled": sum(
                r[key] * r["initial"] < 0 and r["initial"] == r["truth"] for r in rows
            ),
            "tick_hits": sum(r[key] == r["tick"] for r in rows),
            "prior_hits": sum(r["prior"] == r["tick"] for r in rows),
            "revision_hits": sum(r[key] == r["revision"] for r in rows),
            "persistence_hits": sum(r["initial"] == r["revision"] for r in rows),
            "target_hits": sum(r[key] == r["truth"] for r in rows),
            "baseline_hits": sum(r["initial"] == r["truth"] for r in rows),
        }
    return out


def audit(windows, prices, frozen):
    ledger = []
    for w, u in zip(
        windows["initial"]["windows"], windows["revision"]["windows"], strict=True
    ):
        t = w["origin"]
        if t not in frozen:
            continue
        ev = frozen[t]
        prev = prices[date.fromisoformat(w["reference_month"] + "-01")]
        current = prices[date.fromisoformat(ev["month"] + "-01")]
        c = w["cities"][CITY]
        updated = u["cities"][CITY]
        if (
            u["origin"] != t
            or w["issued_on"] != t
            or u["reference_month"] != ev["month"]
            or prev["public_by_day"] > t
            or not t < current["public_by_day"] == u["issued_on"]
            or c["observed_pct"] != updated["observed_pct"]
        ):
            raise ValueError("unmatched or premature monthly release")
        ledger.append(
            {
                **ev,
                "origin": t,
                "released": u["issued_on"],
                "prior": direction(prev["ticks"][CITY][0] - 1000),
                "tick": direction(current["ticks"][CITY][0] - 1000),
                "initial": c["forecast_sign"]["N"],
                "revision": updated["forecast_sign"]["N"],
                "truth": c["observed_sign"],
            }
        )
    return {
        "ledger": ledger,
        "available": diagnostic(ledger, False),
        "paired": diagnostic(ledger, True),
    }


def changes(rows, key):
    events = []
    spaced = []
    for i, w in enumerate(rows):
        c = w["cities"][CITY]
        if c["forecast_sign"][key] == c["forecast_sign"]["N"]:
            continue
        gain = int(hit(c, key)) - int(hit(c, "N"))
        events.append([w["origin"], gain])
        if not spaced or i >= spaced[-1][0] + 6:
            spaced.append((i, gain))
    return {
        "events": events,
        "spaced_n": len(spaced),
        "spaced_net": sum(g for _, g in spaced),
    }


def evaluate(rows, reference):
    local = [{"origin": w["origin"], "cities": {CITY: w["cities"][CITY]}} for w in rows]
    study = [w for w in local if "2013-04" <= w["origin"] < "2020-11"]
    panels = {
        "all": rows,
        "recent": rows[-70:],
        "beijing": local,
        "study": study,
        "early": [w for w in study if w["origin"] < "2017"],
        "later": [w for w in study if w["origin"] >= "2017"],
    }
    out = {k: summarize(v, PAIRS) for k, v in panels.items()}
    for period in ("all", "recent"):
        if out[period]["scores"]["N"] != reference[period]["rebuilt"]:
            raise ValueError("unmatched N")
    out["changes"] = {k: changes(rows, k) for k in "FPVD"}
    for key, action in out["changes"].items():
        if (
            sum(g for _, g in action["events"])
            != out["all"]["pairs"][key + "-N"]["net"]
        ):
            raise ValueError("unmatched actions")
    out["checks"] = {
        "periods": all(
            out[p]["pairs"]["F-N"]["net"] > 0
            and out[p]["pairs"]["F-N"]["mae_delta_pp"] <= 0
            and out[p]["scores"]["F"]["coverage"] == out[p]["scores"]["N"]["coverage"]
            for p in ("all", "early", "later")
        ),
        "controls": all(out["all"]["pairs"]["F-" + k]["net"] > 0 for k in "PV"),
        "spaced": out["changes"]["F"]["spaced_net"] > 0,
        "intervals": all(
            q["F-N"]["hit_delta_pp"][0] > 0 for q in out["all"]["intervals"].values()
        ),
    }
    return out
