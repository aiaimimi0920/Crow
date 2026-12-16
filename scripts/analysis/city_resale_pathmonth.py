"""Rebuild both risk cohorts from an identical start on separate price clocks."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from . import city_resale_pathrisk as risk
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK
from .run_city_resale_pathrisk import metrics


def distinct(triple):
    a, b, w = triple
    for now, later in ((a, b), (b, w)):
        m = date.fromisoformat(now["reference_month"] + "-01")
        if (
            str(add_months(m, 1))[:7] != later["reference_month"]
            or now["issued_on"] >= later["issued_on"]
        ):
            raise ValueError("non-consecutive price vintages")
    return {
        k: risk.state(
            a["cities"][k]["forecast_pct"]["A"],
            b["cities"][k]["forecast_pct"]["A"],
            c["forecast_pct"],
        )
        for k, c in w["cities"].items()
    }


def replay(panel, stage, cal):
    g = panel[stage]
    groups = g["groups"]
    seq = g["windows"]
    pools = [("joint", "market16"), ("market16", "donors")]
    books = defaultdict(lambda: defaultdict(list))
    for target, source in pools:
        if set(groups[source]) & set(
            groups[target] + groups["primary"] + groups["external"]
        ):
            raise ValueError("invalid donor pool")
    cursor = 21
    tape = []
    archive = {}
    for i, w in enumerate(seq):
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = date.fromisoformat(w["issued_on"])
        preds = {}
        if i >= 21:
            archive[i] = (distinct(seq[i - 2 : i + 1]), risk.states(panel, stage, i))
            while cursor < i and risk.ready(seq[cursor], m, at, cal):
                for j, features in enumerate(archive[cursor]):
                    for target, source in pools:
                        risk.learn(
                            books[target, j],
                            cursor,
                            seq[cursor],
                            features,
                            groups[source],
                            cal,
                            m,
                            at,
                        )
                cursor += 1
            for target, _ in pools:
                cache = {}
                for k in groups[target]:
                    result = []
                    for j, features in enumerate(archive[i]):
                        key = features[k]
                        if key and (j, key) not in cache:
                            cache[j, key] = risk.estimate(books[target, j], key)
                        result.append(cache.get((j, key)))
                    preds[k] = result
        cells = {}
        for k, c in w["cities"].items():
            p, q = preds.get(k, (None, None))
            info = {"actions": p["actions"]} if p and p["actions"] else None
            cells[k] = dict(trace.apply(c, info), risk=p, consecutive=q)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "last": cursor - 1 if cursor > 21 else None,
            }
        )
    return tape


def contrast(seq, keys, old):
    blocks = defaultdict(list)
    buckets = defaultdict(Counter)
    levels = Counter()
    for w in seq:
        t = w["origin"]
        for k in keys:
            c = w["cities"][k]
            p, q = c["risk"], c["consecutive"]
            n = c["forecast_sign"]["A"]
            net = -n * c["observed_sign"]
            for name, a, b in (
                ("vs_original", old[t].get(k), q and q["actions"]),
                ("vs_consecutive", q and q["actions"], p and p["actions"]),
            ):
                mode = ("old" if a and "P" in a else "") + (
                    "new" if b and "P" in b else ""
                )
                if mode:
                    buckets[name, mode].update(n=1, net=net)
            if p and p["rate"] is not None and p["rate"] > Fraction(1, 2):
                levels[p["rate"]] += net
            if not (p and q) or p["rate"] is None or q["rate"] is None:
                continue
            probs = {"base": p["base"], "monthly": p["rate"], "consecutive": q["rate"]}
            blocks[t, n].append((probs, net))
    return {
        "overlap": {name + "_" + mode: dict(v) for (name, mode), v in buckets.items()},
        "scores": {k: metrics(blocks, k) for k in ("base", "monthly", "consecutive")},
    }, levels
