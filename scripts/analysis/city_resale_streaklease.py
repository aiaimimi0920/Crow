"""Distinguish a newly expired alert from a fresh disagreement with N."""

from collections import Counter, defaultdict

from .city_resale_flatfill import history
from .city_resale_gtvhabit import random_subset
from .city_resale_origintrace import apply
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def expiry(previous, current):
    h = current["A"]
    return previous["L"] == h == current["L"] and previous["A"] * h < 0


def merge(base, expired, counter, n_conflict):
    if base:
        return "PBCD"
    if not counter or not (expired or n_conflict):
        return ""
    return ("P" if expired else "") + ("C" if n_conflict else "") + "D"


def prior_reason(old, wave):
    if old["forecast_pct"]["J"] != wave["forecast_pct"]["J"]:
        raise ValueError("different source anchor")
    if "P" in wave["flags"]:
        if old["forecast_pct"]["A"] != wave["forecast_pct"]["P"]:
            raise ValueError("inconsistent alert")
        return "annual" if "A" in wave["flags"] else "concentrated"
    return "other"


def replay(g, cal, stage, base, streak, wave):
    tape = []
    for i, w in enumerate(g["windows"]):
        history(cal, w, 2 if stage == "initial" else 1)
        if any(w[x] != wave[i][x] for x in CLOCK):
            raise ValueError("different loadwave issue")
        t = w["origin"]
        rows = {}
        pool = []
        for k, c in w["cities"].items():
            h = c["forecast_sign"]
            b = "P" in base.get(t, {}).get(k, {}).get("actions", "")
            counter = "P" in streak.get(t, {}).get(k, {}).get("actions", "")
            old = g["windows"][i - 1]["cities"][k] if i >= 20 else None
            expired = bool(old and expiry(old["forecast_sign"], h))
            if expired and not b:
                pool.append(k)
            flags = merge(b, expired, counter, h["A"] * h["N"] < 0)
            if flags:
                row = {"actions": flags, "month": w["reference_month"]}
                if counter and expired:
                    row["source"] = prior_reason(old, wave[i - 1]["cities"][k])
                    prev = (
                        g["windows"][i - 2]["cities"][k]["forecast_sign"]
                        if i >= 21
                        else None
                    )
                    row["repeat"] = bool(
                        prev and prev["A"] == -h["A"] and prev["L"] == h["A"]
                    )
                rows[k] = row
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "pool": pool,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def controls(seq, keys):
    buckets = defaultdict(list)
    for w in seq:
        for k in w["pool"]:
            if k not in keys:
                continue
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            net = -h * c["observed_sign"]
            if not net:
                raise ValueError("flat control label")
            used = "P" in w["rows"].get(k, {}).get("actions", "")
            buckets[w["origin"], h].append((net, used))
    batches = []
    for rows in buckets.values():
        hits = sum(v > 0 for v, _ in rows)
        batches.append((hits, len(rows) - hits, sum(a for _, a in rows)))
    return {**random_subset(batches), "pool": sum(map(len, buckets.values()))}


def additions(seq, ledger):
    changes = {}
    for arm in "PCD":
        rows = [r for r in ledger if arm in r["actions"] and "B" not in r["actions"]]
        month = Counter()
        for r in rows:
            month[r["origin"]] += r["net"]
        values = [month[w["origin"]] for w in seq]
        q = summarize(rows, arm)
        changes[arm] = {
            **q,
            "outside_2019": q["net"] - q["by_year"].get("2019", 0),
            "drop_six": q["net"]
            - max(sum(values[j : j + 6]) for j in range(len(values) - 5)),
        }
    return changes


def first(results, key):
    pairs = {}
    for arm in "PCD":
        values = defaultdict(list)
        for z in results.values():
            for r in z["audit"][key]["ledger"]:
                if arm in r["actions"] and "B" not in r["actions"]:
                    values[r["month"], r["city"]].append([r["issued"], r["net"]])
        pairs[arm] = {
            "n": len(values),
            "net": sum(min(rows)[1] for rows in values.values()),
            "repeated": [
                [t, k, sorted(rows)]
                for (t, k), rows in sorted(values.items())
                if len(rows) > 1
            ],
        }
    return pairs
