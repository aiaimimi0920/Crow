"""Leave the target city out of all mature months, including the naive comparator."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from statistics import mean

from . import city_resale_origintrace as trace
from . import city_resale_pathrisk as risk
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK
from .run_city_resale_pathrisk import metrics


def train(book, j, w, states, members, cal, m, at):
    month = defaultdict(dict)
    for k in members:
        key = states[k]
        if key:
            row = defaultdict(list)
            risk.learn(row, j, w, states, [k], cal, m, at)
            hit = int(row[key][0][1])
            month[key][k] = month[None][k] = hit
    for key, votes in month.items():
        book[key].append((j, sum(votes.values()), votes))


def rates(months, city):
    out = {}
    for j, total, votes in months:
        n = len(votes) - int(city in votes)
        if n:
            out[j] = Fraction(total - votes.get(city, 0), n)
    return out


def estimate(local, cross, naive):
    def avg(rows):
        return mean(rows.values()) if len(rows) >= 6 else None

    p, q = avg(local), avg(cross)
    overlap = local.keys() & cross.keys()
    common = len(overlap) >= 6
    both = p is not None and q is not None
    half = Fraction(1, 2)
    direct = p is not None and p > half
    robust = direct and risk.stable([(j, v, None) for j, v in local.items()])
    flags = "".join(
        arm
        for arm, yes in zip(
            "PBCD",
            (robust, direct, both and min(p, q) > half, both and p + q > 1),
            strict=True,
        )
        if yes
    )
    return {
        "actions": flags,
        "counts": [len(local), len(cross), len(overlap)],
        "scores": {
            "same": p,
            "cross": q,
            "naive": avg(naive),
            "same_matched": mean(local[j] for j in overlap) if common else None,
            "cross_matched": mean(cross[j] for j in overlap) if common else None,
        },
    }


def replay(panel, stage, cal, old):
    g = panel[stage]
    groups = g["groups"]
    pools = [set(groups[k]) for k in ("donors", "market16")]
    protected = set(groups["primary"]) | set(groups["external"])
    if (
        pools[0] & pools[1]
        or (pools[0] | pools[1]) & protected
        or pools[0] | protected != set(groups["joint"])
    ):
        raise ValueError("invalid donor split")
    books = [defaultdict(list), defaultdict(list)]
    start = cursor = 20
    archive = {}
    tape = []
    for i, (w, anchor) in enumerate(zip(g["windows"], old, strict=True)):
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = date.fromisoformat(w["issued_on"])
        archive[i] = risk.states(panel, stage, i) if i >= start else {}
        while cursor < i and risk.ready(g["windows"][cursor], m, at, cal):
            for pool, book in zip(pools, books, strict=True):
                train(
                    book,
                    cursor,
                    g["windows"][cursor],
                    archive[cursor],
                    pool,
                    cal,
                    m,
                    at,
                )
            cursor += 1
        last = cursor - 1 if cursor > start else None
        if anchor["origin"] != w["origin"] or anchor["last"] != last:
            raise ValueError("different maturity clock")
        cells = {}
        for k, c in w["cities"].items():
            key = archive[i].get(k)
            v = None
            prior = anchor["rows"].get(k)
            if key:
                own = int(k in pools[1])
                a, b = books[own], books[1 - own]
                v = estimate(rates(a[key], k), rates(b[key], k), rates(a[None], k))
            q = v["scores"]["cross"] if v else None
            if (str(q) if q is not None else None) != (prior[1] if prior else None):
                raise ValueError("cross-pool rate drift")
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(
                trace.apply(c, info), estimate=v, prior=bool(prior and "P" in prior[-1])
            )
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "last": last})
    return tape


def forecast(w):
    rows = {}
    for k, c in w["cities"].items():
        v = c["estimate"]
        if v:
            rows[k] = [
                v["actions"],
                *v["counts"],
                *[str(x) if x is not None else None for x in v["scores"].values()],
            ]
    return {"origin": w["origin"], "last": w["last"], "rows": rows}


def compare(tape, keys):
    counts = Counter()
    overlap = defaultdict(Counter)
    all_rows, matched = defaultdict(list), defaultdict(list)
    for w in tape:
        for k in keys:
            c = w["cities"][k]
            v = c["estimate"]
            if not v:
                continue
            p = v["scores"]
            h = c["forecast_sign"]["A"]
            net = -h * c["observed_sign"]
            label = ("cross" if c["prior"] else "") + (
                "same" if "P" in v["actions"] else ""
            )
            if label:
                overlap[label].update(n=1, net=net)
            counts.update(
                states=1,
                same=int(p["same"] is not None),
                cross=int(p["cross"] is not None),
            )
            if p["same"] is not None and p["cross"] is not None:
                block = w["origin"], h
                all_rows[block].append((p, net))
                if p["same_matched"] is not None:
                    matched[block].append((p, net))

    def score(data, key):
        z = metrics(data, key)
        if z["n"]:
            z.update(
                predicted=mean(
                    float(p[key]) for rows in data.values() for p, _ in rows
                ),
                actual=(z["tp"] + z["fn"]) / z["n"],
            )
        return z

    return {
        "counts": dict(counts),
        "overlap": {k: dict(v) for k, v in overlap.items()},
        "all": {k: score(all_rows, k) for k in ("same", "cross", "naive")},
        "matched": {
            k: score(matched, k)
            for k in ("same", "cross", "same_matched", "cross_matched")
        },
    }
