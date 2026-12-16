"""Replace the expanding prior but retain the frozen same-state risk difference."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from statistics import mean

from . import city_resale_origintrace as trace
from . import city_resale_pathpool as pool
from . import city_resale_pathrisk as risk
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK
from .run_city_resale_pathrisk import metrics

NAMES = ("adjusted", "prior", "recent", "raw", "local")


def estimate(anchor, base, exact, last):
    if base and max(base) > last or exact and max(exact) > last:
        raise ValueError("unavailable origin")
    if len(exact) != anchor[1] or not exact.keys() <= base.keys():
        raise ValueError("state month mismatch")
    if len(exact) < 6:
        return None
    raw = mean(exact.values())
    prior = mean(base.values())
    if raw != Fraction(anchor[4]) or prior != Fraction(anchor[6]):
        raise ValueError("different leave-city-out estimate")
    months = set(range(last - 35, last + 1))
    if not months <= base.keys():
        return None
    recent = mean(base[j] for j in months)
    batch = months & exact.keys()
    local = mean(exact[j] for j in batch) if len(batch) >= 6 else None
    p = max(Fraction(0), min(Fraction(1), raw - prior + recent))
    b = p > Fraction(1, 2)
    c = local is not None and local > Fraction(1, 2)
    actions = (
        ("P" if b and "P" in anchor[0] else "")
        + ("B" if b else "")
        + ("C" if c else "")
        + ("D" if b and c else "")
    )
    return {
        "actions": actions,
        "age": last - max(exact),
        "scores": dict(zip(NAMES, (p, prior, recent, raw, local), strict=True)),
    }


def replay(panel, stage, cal, frozen):
    g = panel[stage]
    groups = g["groups"]
    pools = [set(groups[name]) for name in ("donors", "market16")]
    if pools[0] & pools[1] or (pools[0] | pools[1]) & set(
        groups["primary"] + groups["external"]
    ):
        raise ValueError("invalid training set")
    books = [defaultdict(list), defaultdict(list)]
    cursor = 20
    archive = {}
    tape = []
    for i, (w, anchor) in enumerate(zip(g["windows"], frozen, strict=True)):
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = date.fromisoformat(w["issued_on"])
        archive[i] = risk.states(panel, stage, i) if i >= 20 else {}
        while cursor < i and risk.ready(g["windows"][cursor], m, at, cal):
            for members, book in zip(pools, books, strict=True):
                pool.train(
                    book,
                    cursor,
                    g["windows"][cursor],
                    archive[cursor],
                    members,
                    cal,
                    m,
                    at,
                )
            cursor += 1
        last = cursor - 1 if cursor > 20 else None
        if anchor["origin"] != w["origin"] or anchor["last"] != last:
            raise ValueError("clock drift")
        cells = {}
        for k, c in w["cities"].items():
            key = archive[i].get(k)
            v = None
            if key and last is not None:
                book = books[int(k in pools[1])]
                v = estimate(
                    anchor["rows"][k],
                    pool.rates(book[None], k),
                    pool.rates(book[key], k),
                    last,
                )
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(trace.apply(c, info), estimate=v)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "last": last})
    return tape


def forecast(w):
    return {
        "origin": w["origin"],
        "last": w["last"],
        "rows": {
            k: [
                v["actions"],
                v["age"],
                *[None if x is None else str(x) for x in v["scores"].values()],
            ]
            for k, c in w["cities"].items()
            if (v := c["estimate"])
        },
    }


def compare(tape, keys):
    blocks = defaultdict(list)
    joint = defaultdict(list)
    stale = Counter()
    for w in tape:
        for k in keys:
            c = w["cities"][k]
            v = c["estimate"]
            if not v:
                continue
            h = c["forecast_sign"]["A"]
            gain = -h * c["observed_sign"]
            row = v["scores"], gain
            name = w["origin"], h
            blocks[name].append(row)
            if row[0]["local"] is not None:
                joint[name].append(row)
            if v["age"] >= 36:
                stale.update(
                    n=1, actual=int(gain == 1), alerts=int(3 * row[0]["adjusted"] >= 1)
                )

    def scores(data, keys):
        out = {}
        for key in keys:
            z = out[key] = metrics(data, key)
            if z["n"]:
                z["predicted"] = mean(
                    float(p[key]) for batch in data.values() for p, _ in batch
                )
                z["actual"] = (z["tp"] + z["fn"]) / z["n"]
        return out

    return {
        "stale": dict(stale),
        "all": scores(blocks, NAMES[:-1]),
        "common": scores(joint, NAMES),
    }
