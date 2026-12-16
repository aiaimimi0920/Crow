"""Swap only donor calls on identical cities. Targets always retain their actual R."""

from collections import defaultdict
from itertools import pairwise
from statistics import mean

from .city_resale_bullmix import dedup
from .city_resale_bulltwin import aligned
from .city_resale_fernblock import metrics
from .city_resale_fernfold import panels
from .city_resale_fernpanel import build_panels, pool
from .city_resale_fernpeer import changes, passes
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept, score, settle


def swap(tape, twin, donors, arm):
    out = []
    for i, ((t, day, cells), w) in enumerate(zip(tape, twin["windows"], strict=True)):
        if i < 19 and set(cells).intersection(donors):
            raise ValueError("early donor")
        if i >= 19 and not set(donors).issubset(cells):
            raise ValueError("missing paired call")
        now = cells.copy()
        for k in set(cells).intersection(donors):
            now[k] = {**cells[k], "R": w["cities"][k]["forecast_pct"][arm]}
        out.append((t, day, now))
    return out


def fit(tape, g, s, cal, twin, folds, arm):
    joined = defaultdict(dict)
    evidence = {}
    for name, donors in folds.items():
        altered = swap(tape, twin, donors, arm)
        predictions, raw = build_panels(altered, g, s, cal, {name: donors})
        evidence.update(raw)
        for key, items in predictions.items():
            joined[key].update(items)
    return joined, evidence


def combine(predictions, original):
    pooled = {a: pool(list(v.values())) for a, v in predictions.items()}
    if original is None or any(not p for p, _, _ in pooled.values()):
        return None, ""
    full, _, flags = pooled["L"]
    reduced, _, simple = pooled["T"]
    p = [[original[i][2], reduced[i][2], full[i][2]] for i in range(2)]
    actions = ("P" if "P" in flags else "") + ("B" if "P" in simple else "")
    actions += ("C" if "P" in flags else "") + ("D" if "D" in flags else "")
    return p, actions


def prepare(prior, joined, folds):
    rows = []
    for a in prior["ledger"]:
        r = {
            j: a[j]
            for j in ("origin", "city", "month", "stage", "R", "h", "block", "issued")
        }
        key = r["origin"], r["city"]
        predictions = {j: v.pop(key) for j, v in joined.items()}
        expected = {j for j, keys in folds.items() if r["city"] not in keys}
        if any(set(v) != expected for v in predictions.values()):
            raise ValueError("missing donor version")
        p, actions = combine(predictions, a["p"])
        simple = a["folds"].get("simple", {}).get("p")
        r.update(
            versions=predictions,
            p=p,
            actions=actions,
            simple=simple,
            original="P" in a["actions"],
        )
        rows.append(r)
    return rows


def compare(rows):
    data = [r for r in rows if r["p"]]
    same = [r for r in data if r["simple"]]
    by_block = defaultdict(int)
    for r in data:
        by_block[r["block"]] += r["net"] * (
            int("P" in r["actions"]) - int("B" in r["actions"])
        )
    v = {
        "original": metrics([r for r in data if r["original"]]),
        "blocks": dict(by_block),
        "drop_best": sum(by_block.values()) - max([0, *by_block.values()]),
        "common": None,
    }
    for arm in "LT":
        v[arm] = [
            len(data),
            sum(
                mean(int(f["p"][0][2] > 0.5) for f in r["versions"][arm].values())
                for r in data
            ),
            sum(
                r["net"]
                * mean(int(f["p"][0][2] > 0.5) for f in r["versions"][arm].values())
                for r in data
            ),
        ]
    if same:
        stages = [
            [r for r in same if r["original"]],
            [r for r in same if "P" in r["actions"]],
            [r for r in same if "B" in r["actions"]],
            [r for r in same if r["simple"][0][2] > 0.5],
        ]
        m = [metrics(cells) for cells in stages]
        v["common"] = {
            "n": len(same),
            "scores": m,
            "diff": [a[1] - b[1] for a, b in pairwise(m)],
        }
    return v


def replay(panel, old, cal, parent, reference, twin):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        aligned(g, twin[s])
        folds = panels(g["groups"])
        folds.pop("simple")
        z = out[s] = {"checks": {"independent": False}, "folds": folds, "evidence": {}}
        joined = {}
        for arm in "LT":
            joined[arm], z["evidence"][arm] = fit(tape, g, s, cal, twin[s], folds, arm)
        targets = labels(g["windows"], cal)
        for group in GROUPS:
            keys = g["groups"][group]
            seq = tape if group == "primary" else tape[19:]
            prior = parent[s][group]
            rows = prepare(prior, joined, folds)
            settle(rows, targets, cal)
            q = z[group] = score(seq, keys, targets, rows, prior)
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                v = q[tag]
                if v["scores"]["J"] != prior[tag]["scores"]["J"]:
                    raise ValueError("changed comparator")
                v["previous"] = reference[s][group][tag]["scores"]["P"]
                part = [r for r in rows if r["origin"] >= seq[i][0]]
                rest = [r for r in part if r["origin"][:7] != "2021-07"]
                v["changes"] = changes(part)
                v["outside"] = changes(rest)
                v["compare"] = compare(part)
                v["excluded"] = compare(rest)
        if any(joined.values()):
            raise ValueError("extra target")
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            z["checks"][group + "_P"] = (
                passes(q) and q["all"]["compare"]["drop_best"] > 0
            )
            for a in "CD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
