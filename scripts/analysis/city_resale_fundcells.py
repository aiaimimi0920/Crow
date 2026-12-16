"""Learn direction corrections only from recurring prior-year financing states."""

from collections import Counter, defaultdict
from datetime import date
from itertools import combinations

from .city_resale_bankshift import POOLS, mature
from .city_resale_flatfill import history
from .city_resale_fundstretch import gap
from .city_resale_landproxy import unanimous
from .city_resale_yearmean import update
from .city_resale_zonebuild import safe
from .run_city_buyer_funds import latest


def state(x):
    if x is None:
        return None
    return [unanimous(x[:2]), unanimous(x[2:]), gap(x)[0]]


def keys(j, local, s):
    if not j or s is None:
        return {}
    key = "".join({-1: "-", 0: "0", 1: "+"}[v] for v in (j, *s))
    if not local:
        return {"D": key}
    return {"P": key, "A": key[:3], "B": key[0] + key[3], "C": key[0], "D": key}


def stable(counts):
    return len(counts) >= 2 and sum(counts.values()) > max(counts.values())


def examples(w, members):
    for k in members:
        c = w["cities"][k]
        for a, key in c["keys"].items():
            yield a, key, -c["forecast_sign"]["J"] * c["observed_sign"]


def replay(g, cal, lag, records):
    groups = g["groups"]
    for p, donors in POOLS.items():
        if set(groups[p]) & set(groups[donors]):
            raise ValueError("training overlap")
    db: dict[str, dict[str, dict[str, Counter]]] = {
        p: {a: defaultdict(Counter) for a in "PABCD"} for p in POOLS
    }
    cursor = 19
    tape: list[dict] = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        at = date.fromisoformat(w["issued_on"])
        while cursor < i:
            u = tape[cursor]
            y = u["origin"][:4]
            if y >= w["origin"][:4] or not mature(cal, u, months[-1], at):
                break
            for p, z in POOLS.items():
                for a, key, gain in examples(u, groups[z]):
                    db[p][a][key][y] += gain
            cursor += 1
        report = latest(records, w["origin"], w["issued_on"])
        m = report["observation_month"] if report else None
        s = state(report["x"]) if report and i >= 19 else None
        if m != w["plans"]["report"] or (s is None) != (w["plans"]["votes"] is None):
            raise ValueError("release eligibility changed")
        log: dict = {
            "report": m,
            "state": s,
            "last": tape[cursor - 1]["origin"] if cursor > 19 else None,
        }
        cells = {}
        for p in POOLS:
            rules = {
                a: sorted(k for k, h in counts.items() if stable(h))
                for a, counts in db[p].items()
            }
            log[p] = rules
            for k in groups[p]:
                if k not in w["cities"]:
                    continue
                c = w["cities"][k]
                j = c["forecast_sign"]["J"]
                left, mid, right = [cal[d][1][k] for d in months]
                pos = keys(j, safe(2 * right - left - mid, 2) == -j, s)
                flags = "".join(a for a, v in pos.items() if v in rules[a])
                cells[k] = {**update(c, flags), "keys": pos}
        if cells.keys() != w["cities"].keys():
            raise ValueError("incomplete predictions")
        tape.append({**w, "plans": log, "cities": cells})
    return tape


def upper(table, years):
    def best(drop):
        return sum(
            max(0, sum(v for y, v in row.items() if y not in drop))
            for row in table.values()
        )

    worst, pair = min((best(p), p) for p in combinations(sorted(years), 2))
    return {"net": best(()), "after_years": worst, "years": pair}


def audit(seq, members):
    years = {w["origin"][:4] for w in seq}
    tables: dict[str, dict[str, Counter]] = {a: defaultdict(Counter) for a in "PABCD"}
    releases: dict[str, Counter] = defaultdict(Counter)
    left = 0
    for w in seq:
        y = w["origin"][:4]
        for a, key, gain in examples(w, members):
            tables[a][key][y] += gain
            if a == "P":
                releases[key][w["plans"]["report"]] += 1
        if y not in ("2021", "2024"):
            for k in members:
                c = w["cities"][k]
                if "P" in c["flags"]:
                    left -= c["forecast_sign"]["J"] * c["observed_sign"]
    return {
        "drop_known": left,
        "annual": tables["P"],
        "exposures": releases,
        "ceiling": {a: upper(tab, years) for a, tab in tables.items()},
    }


def stronger(z, info):
    h = z["all"]["scores"]
    return info["drop_known"] > 0 and all(h["P"]["hits"] > h[a]["hits"] for a in "ABC")
