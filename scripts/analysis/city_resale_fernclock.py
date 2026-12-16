"""Separate the effects of training edition, additional maturity and refreshed inputs."""

from collections import defaultdict
from statistics import mean

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_fernfold import impact
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import Learner, accept, features, score, settle, update

STAGES = ("initial", "revision")


def forecast(votes):
    a, b = votes
    if a is None or b is None:
        return None, ""
    flags = ""
    if min(a[0][2], b[0][2]) > 0.5:
        flags += "P"
    if b[0][2] > 0.5:
        flags += "B"
    if "P" in flags:
        flags += "C"
    if min(a[1][2], b[1][2]) > 0.5:
        flags += "D"
    return [
        [(x + y) / 2 for x, y in zip(u, v, strict=True)]
        for u, v in zip(a, b, strict=True)
    ], flags


def snapshot(model, bits):
    return {"months": model.months, "last": model.last, "p": model.predict(bits)}


def decisions(panel, tapes, donors, keys, cal, base, group):
    models = {s: Learner() for s in STAGES}
    pending = {s: {} for s in STAGES}
    spans = {s: {} for s in STAGES}
    source = {
        s: {(r["origin"], r["city"]): r for r in base[s][group]["ledger"]}
        for s in STAGES
    }
    result = {s: [] for s in STAGES}
    pairs = []
    last = ""
    for i, (first, second) in enumerate(
        zip(tapes["initial"], tapes["revision"], strict=True)
    ):
        if first[0] != second[0] or not last < first[1] < second[1]:
            raise ValueError("edition mismatch")
        last = second[1]
        origin = first[0]
        early = {}
        for s, other in (STAGES, STAGES[::-1]):
            t, day, cells = tapes[s][i]
            prev = tapes[s][i - 1][2] if i else {}
            if i >= 20:
                w = panel[s]["windows"][i]
                ref = w["reference_month"]
                ms = history(cal, w, 2 if s == "initial" else 1)
                prices = {k: [cal[m][1][k] for m in ms] for k in cells}
                for name in STAGES:
                    update(models[name], pending[name], cal, ref, day)
                batch = pending[s][origin] = {}
                for k in [*donors, *keys]:
                    f = cells[k]["R"]
                    d = direction(f)
                    if direction(prev[k]["R"]) * d != -1:
                        continue
                    bits = features(prev, cells, spans[s], prices, donors, k)
                    if k in donors:
                        batch[k] = (bits, f)
                        continue
                    own = snapshot(models[s], bits)
                    alt = snapshot(models[other], bits)
                    original = source[s].pop((t, k))
                    if bits != original["bits"] or any(
                        own[j] != original[j] for j in own
                    ):
                        raise ValueError("changed same-edition estimate")
                    p, flags = forecast([own["p"], alt["p"]])
                    r = {
                        "stage": s,
                        "origin": t,
                        "issued": day,
                        "city": k,
                        "bits": bits,
                        "month": ref,
                        "h": d,
                        "R": f,
                        "own": own,
                        "alt": alt,
                        "p": p,
                        "actions": flags,
                    }
                    result[s].append(r)
                    if s == "initial":
                        early[k] = r
                    elif k in early and early[k]["h"] == d and p and early[k]["p"]:
                        first_row = early[k]
                        steps = [
                            first_row["own"]["p"],
                            first_row["alt"]["p"],
                            models[s].predict(first_row["bits"]),
                            own["p"],
                        ]
                        pairs.append(
                            {"origin": t, "city": k, "risks": [x[0][2] for x in steps]}
                        )
            spans[s] = {
                k: spans[s].get(k, 0) + 1
                if k in prev and direction(prev[k]["R"]) * direction(v["R"]) == 1
                else 1
                for k, v in cells.items()
            }
    if any(source.values()):
        raise ValueError("skipped original turn")
    return result, pairs


def contrast(rows):
    bins = defaultdict(list)
    for r in rows:
        if r["p"]:
            left = r["own"]["p"][0][2] > 0.5
            right = r["alt"]["p"][0][2] > 0.5
            bins[int(left) * 2 + int(right)].append(r)
    return {
        name: impact(bins[i])
        for i, name in enumerate(("neither", "other", "own", "both"))
    }


def trace(pairs, rows):
    lookup = {(r["origin"], r["city"]): r for r in rows}
    stats = []
    for i in range(4):
        active = [lookup[r["origin"], r["city"]] for r in pairs if r["risks"][i] > 0.5]
        stats.append(impact(active))
    return {"rows": pairs, "steps": stats}


def replay(panel, old, cal, base, reference):
    tapes = {s: calls(panel[s], old[s], s, cal) for s in STAGES}
    out = {s: {"checks": {"independent": False}} for s in STAGES}
    groups = panel["initial"]["groups"]
    if groups != panel["revision"]["groups"]:
        raise ValueError("unmatched panels")
    for group in GROUPS:
        keys = groups[group]
        donors = groups["market16" if group == "other48" else "other48"]
        rows, pairs = decisions(panel, tapes, donors, keys, cal, base, group)
        for s, z in out.items():
            targets = labels(panel[s]["windows"], cal)
            part = rows[s]
            settle(part, targets, cal)
            seq = tapes[s] if group == "primary" else tapes[s][19:]
            q = z[group] = score(seq, keys, targets, part, base[s][group])
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                q[tag]["previous"] = reference[s][group][tag]["scores"]["P"]
                subset = [r for r in part if r["origin"] >= seq[i][0]]
                q[tag]["contrast"] = contrast(subset)
                q[tag]["own_risk"] = mean(
                    (r["own"]["p"][0][2] - r["truth"][0]) ** 2 for r in subset if r["p"]
                )
            if s == "revision":
                q["trace"] = trace(pairs, part)
        all_rows = rows["initial"] + rows["revision"]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(all_rows, "P")
            q["other"] = dedup(all_rows, "B")
            for a in "PCD":
                z["checks"][group + "_" + a] = accept(q, a) and (
                    a != "P" or q["all"]["risk"][0]["row"][2] < q["all"]["own_risk"]
                )
    return out
