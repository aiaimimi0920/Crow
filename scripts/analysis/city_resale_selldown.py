"""Separate volume and credit reversals; test monthly concessions without later prices."""

from math import prod

from .city_fold_harness import project
from .city_resale_localcredit import prior
from .city_resale_misscope import majority
from .city_resale_signedrelease import SIGNING, view
from .city_resale_twinprice import votes
from .city_resale_weakclock import prices
from .city_reversal_metrics import paired
from .run_city_resale_turnspan_source import TARGETS

WEEKLY = set(TARGETS) - set(SIGNING) - {"广州"}
ARMS = "FBCHTWXLDR"
PAIRS = tuple(k + "-F" for k in "BCHTWXLD") + (
    "R-K",
    "B-J",
    "B-N",
    "B-K",
    "F-J",
    "C-J",
    "B-C",
)
TRIAL = "OASY"


def price_state(seq):
    if len(seq) != 5:
        raise ValueError("expected exactly five released changes")
    return {
        "early": prod(2 * v + 1 for v in seq[:3]) < 2000**3,
        "H": prod(2 * v + 1 for v in seq[-3:]) < 2000**3,
        "B": max(seq) < 1000,
        "T": max(seq[-3:]) < 1000,
        "W": max(seq) <= 1000,
    }


def quantity(data, weekly, k, t):
    if k in WEEKLY:
        status, z = weekly.get(t[:7], {}).get(k, ("no_anchor", None))
        if status not in ("checked", "unchecked") or not z["safe"]:
            return None
        return {
            "type": "weekly",
            "status": status,
            "safe": z["safe"],
            "week": z["week"],
            "rise": z["safe"] > 0 and z["week"] > 0,
        }
    v = view(data[k], t, t, 1)
    if v["status"] != "ok":
        return None
    if v["published"] >= t:
        raise ValueError("late volume")
    return {
        "type": "gz" if k == "广州" else "signed",
        "rise": v["steady"] == 1,
        "published": v["published"],
        "period": v["period"],
        "bounds": v["bounds"],
    }


def predict(j, flags, rise, credit, old_rise, old_credit, double_cut):
    if j >= 0:
        raise ValueError("only reconsider a negative forecast")
    volume = flags["early"] and rise
    use = {
        "F": True,
        "C": False,
        "X": not flags["B"],
        "D": not double_cut,
        **{a: flags[a] for a in "BHTW"},
    }
    p = {k: -j / 2 if credit or volume and allow else j for k, allow in use.items()}
    p["L"] = j / 2 if p["B"] != p["F"] else p["B"]
    p["K"] = -j / 2 if old_credit or flags["early"] and old_rise else j
    p["R"] = -j / 2 if old_credit or flags["B"] and old_rise else j
    return p


def experiment(j, fall, rise):
    return {
        a: -j / 2 if yes else j
        for a, yes in zip(
            TRIAL, (rise, fall, rise and fall, rise and not fall), strict=True
        )
    }


def has_credit(d):
    return d["cross"] and d["rise"]


def replay(rows, peers, cal, old, new, loans, weekly, articles):
    seq, log = [], []
    trials = {a: [] for a in ("signed", "gz", "weekly")}
    for w in rows:
        t = w["origin"]
        active = t >= "2021-07"
        if active:
            market, _, counts = peers[t]
            if market["issued_on"] != w["issued_on"]:
                raise ValueError("different peer clock")
            before, after = (prior(w, x, loans) for x in (old, new))
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["J"]
            p = dict.fromkeys(ARMS, j)
            if (
                active
                and j < 0
                and k in (set(new) | WEEKLY)
                and majority(counts, -1) == -1
            ):
                if j != market["cities"][k]["forecast_pct"]["J"]:
                    raise ValueError("changed J")
                ticks = prices(cal, k, t)
                flags = price_state(ticks)
                v = quantity(new, weekly, k, t)
                credit = k in SIGNING and has_credit(after[k])
                sale = articles.get((t, k), [])
                if any(r["published"] >= w["issued_on"] for r in sale):
                    raise ValueError("late article")
                cut = votes(sale)["E"] < 0
                if k in SIGNING:
                    prev = quantity(old, weekly, k, t)
                    p = predict(
                        j,
                        flags,
                        bool(v and v["rise"]),
                        credit,
                        bool(prev and prev["rise"]),
                        has_credit(before[k]),
                        cut,
                    )
                trial = {}
                if v and flags["early"]:
                    trial = experiment(j, flags["B"], v["rise"])
                    trials[v["type"]].append(project(c, {**trial, "J": j}))
                if v or credit or f["K"] != j:
                    log.append(
                        {
                            "origin": t,
                            "issued": w["issued_on"],
                            "city": k,
                            "j": j,
                            "ticks": ticks,
                            "volume": v,
                            "credit": credit,
                            "cut": cut,
                            "trial": trial,
                            "forecast": p,
                            "actual": c["observed_pct"],
                            "truth": c["observed_sign"],
                        }
                    )
            if p.get("K", j) != f["K"]:
                raise ValueError("different legacy reversal")
            cells[k] = project(c, {**p, "J": j, "K": f["K"], "N": f["N"]})
        seq.append({**w, "cities": cells})
    cross = {key: {a: paired(cs, a, "J") for a in TRIAL} for key, cs in trials.items()}
    return seq, log, cross


def verify_events(log, reference):
    expected = {
        (r["origin"], r["city"]): (r["j"], r["credit"], r["ticks"])
        for r in reference
        if "F" in r["active"]
    }
    actual = {
        (r["origin"], r["city"]): (r["j"], r["credit"], r["ticks"])
        for r in log
        if r["forecast"]["F"] != r["j"]
    }
    if actual != expected or len(log) != len({(r["origin"], r["city"]) for r in log}):
        raise ValueError("different refilled reversals")
