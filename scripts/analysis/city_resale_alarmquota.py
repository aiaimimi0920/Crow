"""Does the alarm count among other cities identify weak own-city calls?"""

from collections import Counter
from math import fsum

from .city_resale_alarmcohort import choose, concentration
from .city_resale_fanbrake import effect, impact
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

TAGS = ("primary", "other48", "market16", "donors", "external")


def flags(old, new):
    if old and new:
        return "PBCD"
    return "PB" if old else "PD" if new else ""


def cutoff(pool, alarms, voters):
    n = len(alarms & voters)
    if not n:
        return None
    return sorted(pool[k][0] for k in voters)[n - 1]


def fraction(pool, alarms):
    limit = cutoff(pool, alarms, pool.keys())
    if limit is None:
        return {}
    left = sum(x < limit for x, y in pool.values())
    tied = sum(x == limit for x, y in pool.values())
    return {
        k: (len(alarms) - left) / tied if x == limit else float(x < limit)
        for k, (x, y) in pool.items()
    }


def select(g, w, prices, ref):
    alerts = {k for k, r in ref.items() if "P" in r["actions"]}
    result = {mode: {} for mode in ("local", "transfer", "strict")}
    verified = {}
    for h in (-1, 1):
        pool = {}
        for k, r in w["cities"].items():
            f = r["forecast_pct"]
            if min(h * f["A"], h * f["L"]) > 0 and (prices[k] - 1000) * h >= 0:
                pool[k] = (abs(f["A"]), abs(prices[k] - 1000))
        voters = set(g["groups"]["donors"]) & pool.keys()
        for tag in TAGS[:3]:
            home = {k: pool[k] for k in g["groups"][tag] if k in pool}
            old = home.keys() & alerts
            if old:
                ranked = choose(home, old)
                verified.update(ranked)
                weights = fraction(home, old)
                for k, r in ranked.items():
                    result["local"][k] = {
                        "actions": flags(k in old, "B" in r),
                        "weight": weights[k],
                    }
            for k, (x, _) in home.items():
                peers = voters - {k}
                lim = cutoff(pool, alerts, peers)
                for mode in ("transfer", "strict"):
                    new = lim is not None and (
                        x < lim if mode == "strict" else x <= lim
                    )
                    if new or k in old:
                        result[mode][k] = {
                            "actions": flags(k in old, new),
                            "threshold": lim,
                            "count": len(peers & alerts),
                            "available": len(peers),
                        }
    if verified != {k: r["actions"] for k, r in ref.items()}:
        raise ValueError("unmatched original calls")
    return result


def replay(g, cal, stage, cohort):
    donors = set(g["groups"]["donors"])
    if len(donors) != 36 or donors & set(
        g["groups"]["primary"] + g["groups"]["market16"] + g["groups"]["external"]
    ):
        raise ValueError("donor overlap")
    tapes = {mode: [] for mode in ("transfer", "strict", "local")}
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = select(g, w, cal[end][1], cohort.get(w["origin"], {}))
        for mode, events in rows.items():
            tapes[mode].append(
                {
                    **{x: w[x] for x in CLOCK},
                    "rows": events,
                    "cities": {
                        k: apply(c, events.get(k)) for k, c in w["cities"].items()
                    },
                }
            )
    return tapes


def summarize(rows, cut, n):
    monthly = Counter()
    for r in rows:
        monthly[r["origin"]] += r["net"]
    return {
        "n": len(rows),
        "monthly": dict(monthly),
        "net": sum(monthly.values()),
        "recent": sum(v for k, v in monthly.items() if k >= cut),
        "adverse": sum(r["adverse"] for r in rows),
        "mae_change_pp": fsum(r["delta"] for r in rows) / n,
        "drop_six": concentration(rows)["drop_six"],
    }


def audit(z, g, tape, local):
    for tag in TAGS:
        keys = g["groups"][tag]
        windows = tape if tag == "primary" else tape[19:]
        q = z["signal"].setdefault(tag, {})
        rows = z["audit"][tag]["ledger"]
        for flag, code in (("PB", "old_only"), ("PD", "new_only"), ("PBCD", "shared")):
            q[code] = summarize(
                [r for r in rows if r["actions"] == flag],
                windows[-70]["origin"],
                len(keys) * len(windows),
            )
        if local:
            q["ties"] = sum(0 < r["weight"] < 1 for r in rows)
            q["expected"] = fsum(r["net"] * r["weight"] for r in rows)
        if tag in ("donors", "external"):
            q["loss"] = effect(
                [
                    [
                        impact(w["cities"][k])
                        for k in keys
                        if "P" in w["rows"].get(k, {}).get("actions", "")
                    ]
                    for w in windows
                ],
                len(keys),
                False,
            )


def first(panel, results):
    out = {}
    for tag in TAGS:
        out[tag] = {}
        for key in ("union", "added"):
            seen = {}
            for s, z in results.items():
                lookup = {
                    w["origin"]: w["reference_month"] for w in panel[s]["windows"]
                }
                for r in z["audit"][tag]["ledger"]:
                    if "P" not in r["actions"] or (
                        key == "added" and "B" in r["actions"]
                    ):
                        continue
                    ident = (r["city"], lookup[r["origin"]])
                    if ident not in seen or seen[ident]["issued"] > r["issued"]:
                        seen[ident] = r
            out[tag][key] = {
                "n": len(seen),
                "net": sum(v["net"] for v in seen.values()),
            }
    return out
