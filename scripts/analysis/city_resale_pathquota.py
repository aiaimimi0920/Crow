"""Fit one model per held-out block and exchange only the score ordering."""

from collections import deque
from datetime import date

from . import city_resale_origintrace as trace
from . import city_resale_pathrank as rank
from . import city_resale_pathrisk as risk
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK


def folds(groups):
    protected = set(groups["primary"] + groups["external"])
    donors = set(groups["donors"])
    other = set(groups["market16"])
    if (
        (len(protected), len(donors), len(other)) != (16, 36, 16)
        or len(protected | donors | other) != 68
        or protected | donors != set(groups["joint"])
    ):
        raise ValueError("unexpected training universe")
    plans = {"protected": (sorted(protected), donors)}
    for name, pool, n in (("donor", donors, 3), ("other", other, 2)):
        for j in range(n):
            held = sorted(pool)[j::n]
            plans[name + str(j)] = (held, pool - set(held))
    return plans


def order(scores, name):
    other = "C" if name == "B" else "B"
    return sorted(scores, key=lambda k: (-scores[k][name], -scores[k][other], k))


def permute(raw):
    out = {k: {"recent": v["recent"], "B": v["B"], "C": v["P"]} for k, v in raw.items()}
    a, b = order(out, "B"), order(out, "C")
    for x, y in zip(a, b, strict=True):
        out[y]["P"] = out[x]["B"]
        out[x]["D"] = out[y]["C"]
    return {
        k: {"scores": v, "actions": "".join(a for a in "PBCD" if v[a] > 0.5)}
        for k, v in out.items()
    }


def predict(models, plans, features):
    result = {}
    for name, model in models.items():
        ids, pool = plans[name]
        if pool.intersection(ids):
            raise ValueError("training block overlaps test block")
        for h in (-1, 1):
            raw = {
                k: rank.predict(model, features, k, pool)["scores"]
                for k in ids
                if k in features and features[k][0] == h
            }
            result.update(permute(raw))
    return result


def replay(panel, stage, cal, frozen, plans):
    g = panel[stage]
    groups = g["groups"]
    books = {k: deque(maxlen=36) for k in plans}
    seq = g["windows"]
    tape = []
    archive = {}
    cursor = 20
    for i, (w, parent) in enumerate(zip(seq, frozen, strict=True)):
        days = history(cal, w, 2 if stage == "initial" else 1)
        at = date.fromisoformat(w["issued_on"])
        features = {}
        if i >= 20:
            calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
            ticks = {k: tuple(cal[q][1][k] for q in days) for k in calls}
            features = rank.inputs(risk.states(panel, stage, i), calls, ticks, groups)
            archive[i] = features
        while cursor < i and risk.ready(seq[cursor], days[-1], at, cal):
            past = archive.pop(cursor)
            labels = rank.mature(
                seq[cursor],
                past,
                set(groups["donors"] + groups["market16"]),
                cal,
                days[-1],
                at,
            )
            for name, (_, members) in plans.items():
                books[name].append(rank.sufficient(past, labels, members))
            cursor += 1
        last = cursor - 1 if cursor > 20 else None
        if parent["origin"] != w["origin"] or parent["last"] != last:
            raise ValueError("clock mismatch")
        models = {s: rank.fit(list(b)) for s, b in books.items() if len(b) == 36}
        preds = predict(models, plans, features)
        if preds.keys() != parent["rows"].keys():
            raise ValueError("different coverage")
        for k in plans["protected"][0]:
            if k in preds:
                v = preds[k]["scores"]
                p = parent["rows"][k]
                if (v["recent"], v["B"], v["C"]) != (p[1], p[3], p[5]):
                    raise ValueError("different protected score")
        cells = {}
        for k, c in w["cities"].items():
            v = preds.get(k)
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(trace.apply(c, info), estimate=v)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "last": last})
    return tape
