"""Can continuous local prices separate cities tied by all nine warning bits?"""

from collections import defaultdict
from math import fsum, prod
from statistics import mean

from .city_resale_bullmix import dedup
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept, plan, score, settle
from .city_resale_whmix import month


def buckets(rows):
    by_key = defaultdict(list)
    for r in rows:
        if r["p"] is not None:
            by_key[r["stage"], r["origin"], r["h"], tuple(r["bits"])].append(r)
    return [b for b in by_key.values() if len(b) >= 2]


def choose(rows):
    for r in rows:
        r["alert"] = "P" in r["actions"]
        r["actions"] = ""
        r["end"] = ""
    for batch in buckets(rows):
        if any(r["p"] != batch[0]["p"] for r in batch):
            raise ValueError("inconsistent risk within a partition")
        b = sorted(batch, key=lambda r: r["x"])
        if b[0]["x"] == b[1]["x"] or b[-1]["x"] == b[-2]["x"]:
            continue
        b[-1]["end"], b[0]["end"] = "high", "low"
        if b[0]["alert"]:
            b[-1]["actions"], b[0]["actions"] = "PC", "BD"


def decisions(tape, g, s, donors, keys, cal):
    rows = plan(tape, g, s, donors, keys, cal)
    windows = {w["origin"]: w for w in g["windows"]}
    for r in rows:
        ms = history(cal, windows[r["origin"]], 2 if s == "initial" else 1)
        ticks = [cal[m][1][r["city"]] for m in ms]
        r["x"] = -r["h"] * (prod(ticks) - 1000**3)
    choose(rows)
    return rows


def diagnostic(rows):
    classes = buckets(rows)
    auc = defaultdict(list)
    results = defaultdict(list)
    ceiling = 0
    for b in classes:
        t = b[0]["origin"]
        bad = [r["x"] for r in b if r["net"] > 0]
        good = [r["x"] for r in b if r["net"] < 0]
        if bad and good:
            ceiling += min(len(bad), len(good))
            auc[t].append(mean((x > y) + 0.5 * (x == y) for x in bad for y in good))
        for r in b:
            if r["end"]:
                results[r["end"]].append([r["net"], r["delta"]])
        if any(r["end"] for r in b):
            results["uniform"].append([mean(r[j] for r in b) for j in ("net", "delta")])

    monthly = {t: mean(auc[t]) for t in sorted(auc)}
    spaced = {}
    after = ""
    for t, rate in monthly.items():
        if t[:7] >= after:
            spaced[t] = rate
            after = month(t, 6)
    return {
        "classes": len(classes),
        "rows": sum(map(len, classes)),
        "months": len({b[0]["origin"] for b in classes}),
        "mixed": sum(map(len, auc.values())),
        "ceiling": ceiling,
        "by_month": monthly,
        "auc": mean(monthly.values()) if monthly else None,
        "spaced": list(spaced),
        "spaced_auc": mean(spaced.values()) if spaced else None,
        "pairs": len(results["high"]),
        "comparison": {
            k: [fsum(r[i] for r in results[k]) for i in range(2)]
            for k in ("high", "low", "uniform")
        },
    }


def analyze(rows):
    result = {}
    for name, sample in (("all", rows), ("alerts", [r for r in rows if r["alert"]])):
        result[name] = diagnostic(sample)
        result[name + "_outside"] = diagnostic(
            [r for r in sample if r["origin"][:7] != "2021-07"]
        )
    return result


def qualifies(q):
    v = q["all"]["collisions"]["alerts_outside"]
    c = v["comparison"]
    return (
        accept(q, "P")
        and v["auc"] is not None
        and min(v["auc"], v["spaced_auc"]) > 0.5
        and c["high"][0] > max(0, c["low"][0], c["uniform"][0])
    )


def replay(panel, old, cal, prior, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            keys = g["groups"][group]
            pool = "market16" if group == "other48" else "other48"
            seq = tape if group == "primary" else tape[19:]
            rows = decisions(tape, g, s, g["groups"][pool], keys, cal)
            base = prior[s][group]
            if len(rows) != len(base["ledger"]) or any(
                any(r[k] != a[k] for k in ("origin", "city", "h", "bits", "p", "R"))
                or r["alert"] != ("P" in a["actions"])
                for r, a in zip(rows, base["ledger"], strict=True)
            ):
                raise ValueError("different TURNFERN panel")
            targets = labels(g["windows"], cal)
            settle(rows, targets, cal)
            q = z[group] = score(seq, keys, targets, rows, base)
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                ref = reference[s][group][tag]["scores"]
                if any(q[tag]["scores"][a] != ref[a] for a in "JR"):
                    raise ValueError("changed comparison")
                q[tag]["previous"] = ref["P"]
                q[tag]["collisions"] = analyze(
                    [r for r in rows if r["origin"] >= seq[i][0]]
                )
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            z["checks"][group + "_P"] = qualifies(q)
            for a in "CD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
