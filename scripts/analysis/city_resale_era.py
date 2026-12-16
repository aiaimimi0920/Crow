"""Cross-era falsification on a fixed set of cities, with independent voter pools."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_early_cross_source import EXTRA, PEERS
from .city_reversal_metrics import paired
from .run_city_early_cross import cold

MAIN = (*TRAIN_CITIES, *EXTRA)
ALL = (*MAIN, *PEERS)
GROUPS = {"primary": TRAIN_CITIES, "extra": EXTRA, "peers": PEERS}


def calendar(early, primary, books):
    cal = {}
    for m, (at, values) in early.items():
        if primary[m][0] != at:
            raise ValueError("early public day mismatch")
        cal[m] = at, {k: round(v * 10) for k, v in (values | primary[m][1]).items()}
    market, ref = books
    if market.keys() != ref.keys():
        raise ValueError("market months differ")
    for m, source in market.items():
        day = source["public_by_day"]
        if m in cal or day != ref[m]["public_by_day"]:
            raise ValueError("overlap or different release days")
        cal[m] = (
            date.fromisoformat(day),
            {k: (source if k in MAIN else ref[m])["ticks"][k][0] for k in ALL},
        )
    if any(v.keys() != set(ALL) for _, v in cal.values()):
        raise ValueError("unbalanced price panel")
    return cal


def local(cal, w, offset):
    origin = date.fromisoformat(w["origin"])
    t = origin.replace(day=1)
    m = add_months(t, -offset)
    at = origin if offset == 2 else cal[m][0]
    months = [add_months(m, i) for i in (-2, -1, 0)]
    if (
        str(at) != w["issued_on"]
        or str(m)[:7] != w["reference_month"]
        or max(q for q, (d, _) in cal.items() if d <= at) != m
        or any(cal[q][0] > at for q in months)
    ):
        raise ValueError("misaligned publication clock")
    return {k: cold([cal[q][1][k] for q in months]) for k in ALL}


def labels(cal, w):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    months = [add_months(t, i) for i in range(1, 7)]
    dates = [str(cal[m][0]) for m in months]
    if (
        min(dates) <= w["issued_on"]
        or max(dates) != w["label_ready"]
        or str(months[-1])[:7] != w["target_month"]
    ):
        raise ValueError("misaligned outcome window")
    return {k: (prod(cal[m][1][k] for m in months) - 10**18) / 10**16 for k in ALL}


def robust(votes):
    return sum(votes) <= min(0, min(votes))


def decide(old, now, groups, targets):
    delta = {k: direction(v) - direction(old[k]) for k, v in now.items()}
    out = {}
    for k in targets:
        n = now[k]
        s = direction(n)
        arms = "NB" if k in PEERS else "NBP"
        pct = dict.fromkeys(arms, n)
        if s * direction(old[k]) < 0:
            pool = MAIN if k in PEERS else [j for j in MAIN if groups[j] != groups[k]]
            if robust([s * delta[j] for j in pool]):
                pct["B"] = -n / 2
            if "P" in pct and robust([s * delta[j] for j in PEERS]):
                pct["P"] = -n / 2
        out[k] = pct
    return out


def attach(t, calls, truth):
    return {
        k: {
            "origin": t,
            "city": k,
            "forecast_pct": p,
            "forecast_sign": {a: direction(v) for a, v in p.items()},
            "observed_pct": truth[k],
            "observed_sign": direction(truth[k]),
        }
        for k, p in calls.items()
    }


def changed(c, arm):
    p = c["forecast_sign"]
    return p[arm] != p["N"]


def overlap(rows, other, arm):
    groups = {"same": [], "opposite": [], "only_left": [], "only_right": []}
    for l, r in zip(rows, other, strict=True):
        if (l["origin"], l["city"], l["observed_pct"]) != (
            r["origin"],
            r["city"],
            r["observed_pct"],
        ):
            raise ValueError("unpaired switch comparison")
        a, b = changed(l, "B"), changed(r, arm)
        if a and b:
            tag = (
                "same"
                if l["forecast_sign"]["B"] == r["forecast_sign"][arm]
                else "opposite"
            )
        elif not (a or b):
            continue
        else:
            tag = "only_left" if a else "only_right"
        groups[tag].append((l, r))
    return {
        tag: {
            "left": paired([l for l, _ in pairs], "B", "N"),
            "right": paired([r for _, r in pairs], arm, "N"),
        }
        for tag, pairs in groups.items()
    }


def summarize(rows):
    result = {"scores": {a: scores(rows, a) for a in rows[0]["forecast_pct"]}}
    for arm in rows[0]["forecast_pct"]:
        if arm == "N":
            continue
        changes = [c for c in rows if changed(c, arm)]
        by_month = {}
        for c in changes:
            by_month.setdefault(c["origin"], []).append(c)
        net = {t: paired(cs, arm, "N")["net"] for t, cs in by_month.items()}
        pair = paired(rows, arm, "N")
        result[arm] = {
            **pair,
            "actions": len(changes),
            "by_month": net,
            "minus_best": pair["net"] - max([0, *net.values()]),
            "by_truth": {
                str(s): paired([c for c in rows if c["observed_sign"] == s], arm, "N")[
                    "net"
                ]
                for s in (-1, 0, 1)
            },
        }
    if "P" in result:
        result["vs_peers"] = overlap(rows, rows, "P")
    return result


def qualifies(z):
    b = z["B"]
    return (
        b["net"] > 0
        and b["minus_best"] > 0
        and b["mae_delta_pp"] <= 0
        and min(b["by_truth"].values()) >= 0
        and z["scores"]["B"]["directional_n"] >= z["scores"]["N"]["directional_n"]
    )


def report(local_rows, model_rows):
    results = {}
    checks = {}
    for tag, sl in (
        ("early", slice(0, 9)),
        ("bridge", slice(9, 19)),
        ("common", slice(19, None)),
        ("recent", slice(-70, None)),
    ):
        section = {}
        for group, keys in GROUPS.items():
            rows = [w[k] for w in local_rows[sl] for k in keys]
            z = summarize(rows)
            section[group] = {"local": z}
            if group == "extra":
                checks[tag + "_local"] = qualifies(z)
            if group != "peers" and tag in ("common", "recent"):
                other = [w[k] for w in model_rows[sl] for k in keys]
                v = summarize(other)
                section[group].update(model=v, overlap=overlap(rows, other, "B"))
                if group == "extra":
                    checks[tag + "_model"] = qualifies(v)
        results[tag] = section
    return {"results": results, "checks": checks}
