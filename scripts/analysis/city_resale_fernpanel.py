"""Average external full-model panels; compare donors only on common support."""

from collections import defaultdict
from statistics import mean

from .city_resale_bullmix import dedup
from .city_resale_fernblock import calibrate, evaluate, metrics
from .city_resale_fernfold import majority, panels
from .city_resale_fernpeer import passes, stack
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept


def pool(full):
    if len(full) not in (2, 3):
        raise ValueError("wrong external panel count")
    if any(r["p"] is None for r in full):
        return None, None, ""
    cols = [[[r["p"][i][j] for r in full] for j in range(3)] for i in range(2)]
    p = [[mean(col) for col in item] for item in cols]
    aux = {a: mean(r["aux"][a] for r in full) for a in ("raw", "common", "city")}
    flags = "".join(
        a
        for a, v in zip(
            "PBCD", (cols[0][2], cols[0][1], cols[0][2], cols[1][2]), strict=True
        )
        if majority(v)
    )
    return p, aux, flags


def build_panels(tape, g, s, cal, folds):
    joined = defaultdict(dict)
    evidence = {}
    for name, donors in folds.items():
        keys = [k for group in GROUPS for k in g["groups"][group] if k not in donors]
        rows, trace = stack(tape, g, s, donors, keys, cal)
        fits = calibrate(rows, trace, tape, g["windows"], cal)
        evidence[name] = {"fits": fits, "trace": trace}
        for r in rows:
            entries = joined[r["origin"], r["city"]]
            if name in entries:
                raise ValueError("duplicate forecast")
            entries[name] = {
                j: r[j]
                for j in ("p", "aux", "components", "peer_turns", "rank", "base")
            }
    return joined, evidence


def prepare(parent, group, joined, folds):
    rows = []
    for a in parent["ledger"]:
        r = {
            j: a[j]
            for j in ("origin", "city", "month", "stage", "R", "h", "block", "issued")
        }
        entries = joined.pop((r["origin"], r["city"]))
        if set(entries) != {k for k, v in folds.items() if r["city"] not in v}:
            raise ValueError("missing external panel")
        if group == "other48" and entries["simple"]["p"] != a["p"]:
            raise ValueError("changed simple model")
        p, aux, flags = pool([v for k, v in entries.items() if k != "simple"])
        r.update(folds=entries, p=p, aux=aux, actions=flags)
        rows.append(r)
    return rows


def paired(rows):
    ready = [r for r in rows if r["p"] and r["folds"].get("simple", {}).get("p")]
    if not ready:
        return None

    def one(data):
        by_month = defaultdict(list)
        for r, p in data:
            by_month[r["origin"]].append((p - r["truth"][0]) ** 2)
        selected = [r for r, p in data if p > 0.5]
        scale = len(data) // len(ready)
        v = metrics(selected)
        return {
            "per_panel": [x / scale for x in v],
            "row": mean(x for values in by_month.values() for x in values),
            "month": mean(mean(values) for values in by_month.values()),
            "net_by_month": {
                t: sum(r["net"] for r in selected if r["origin"] == t) / scale
                for t in sorted(by_month)
            },
        }

    single = [
        (r, v["p"][0][2])
        for r in ready
        for name, v in r["folds"].items()
        if name != "simple"
    ]
    return {
        "n": len(ready),
        "simple": one([(r, r["folds"]["simple"]["p"][0][2]) for r in ready]),
        "single": one(single),
        "ensemble": one([(r, r["p"][0][2]) for r in ready]),
    }


def replay(panel, old, cal, parent, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        folds = panels(g["groups"])
        joined, evidence = build_panels(tape, g, s, cal, folds)
        z = out[s] = {
            "checks": {"independent": False},
            "folds": folds,
            "evidence": evidence,
        }
        targets = labels(g["windows"], cal)
        for group in GROUPS:
            keys = g["groups"][group]
            seq = tape if group == "primary" else tape[19:]
            prior = parent[s][group]
            rows = prepare(prior, group, joined, folds)
            q = z[group] = evaluate(
                seq, keys, rows, cal, targets, prior, reference[s][group]
            )
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                part = [r for r in rows if r["origin"] >= seq[i][0]]
                q[tag]["matched"] = paired(part)
                q[tag]["excluded"] = paired(
                    [r for r in part if r["origin"][:7] != "2021-07"]
                )
        if joined:
            raise ValueError("extra turn")
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            z["checks"][group + "_P"] = (
                passes(q) and q["all"]["contrast"]["drop_best"] > 0
            )
            for a in "CD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
