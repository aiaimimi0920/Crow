"""Fixed three-way binary partitions for new turns, updated only by settled donor months."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from itertools import product
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, labels
from .city_resale_loadbridge import adverse
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def features(old, now, span, prices, donors, k):
    d = direction(now[k]["R"])
    peers = set(donors) - {k}
    a, b, c = prices[k]
    moves = [
        direction(now[j]["R"])
        for j in peers
        if direction(old[j]["R"]) * direction(now[j]["R"]) < 0
    ]
    return [
        abs(now[k]["R"]) < abs(old[k]["R"]),
        direction(now[k]["J"]) == -d,
        span[k] >= 3,
        (c - 1000) * d < 0,
        (a * b * c - 1000**3) * d < 0,
        (2 * c - a - b) * d < 0,
        2 * sum(direction(now[j]["R"]) == -d for j in peers) > len(peers),
        2 * sum(d * (prices[j][-1] - 1000) < 0 for j in peers) > len(peers),
        d * sum(moves) < 0,
    ]


def leaves(bits, market):
    groups = [range(3), range(3, 6)]
    if market:
        groups.append(range(6, 9))
    return [(indices, tuple(bits[i] for i in indices)) for indices in product(*groups)]


def outcomes(f, y):
    return int(direction(f) * direction(y) < 0), int(abs(f / 2 - y) < abs(f - y))


class Learner:
    def __init__(self):
        self.months = 0
        self.last = None
        self.totals = defaultdict(lambda: [Fraction(0) for _ in range(3)])

    def observe(self, t, batch):
        if self.last and self.last >= t:
            raise ValueError("unordered fit")
        if not batch:
            return
        self.last = t
        self.months += 1
        w = Fraction(1, len(batch))
        for bits, bad, benefit in batch:
            for key in [None, *leaves(bits, False), *leaves(bits, True)]:
                sums = self.totals[key]
                sums[0] += w
                sums[1] += w * bad
                sums[2] += w * benefit

    def predict(self, bits):
        if self.months < 12:
            return None

        def estimate(i):
            q = self.totals[None][i] / self.months
            out = [round(float(q), 12)]
            for market in (False, True):
                cells = [self.totals[j] for j in leaves(bits, market)]
                probs = [float((c[i] + 2 * q) / (c[0] + 2)) for c in cells]
                out.append(round(fsum(probs) / len(probs), 12))
            return out

        return [estimate(1), estimate(2)]


def periods(t):
    m = date.fromisoformat(t).replace(day=1)
    return [add_months(m, j) for j in range(1, 7)]


def update(model, pending, cal, ref, day):
    while pending:
        t = next(iter(pending))
        if month(t, 6) >= ref:
            break
        dates = periods(t)
        if any(str(cal[m][0]) >= day for m in dates):
            raise ValueError("future training target")
        batch = []
        for k, (bits, f) in pending.pop(t).items():
            y = (prod(cal[m][1][k] for m in dates) - 10**18) / 10**16
            batch.append((bits, *outcomes(f, y)))
        model.observe(t, batch)


def plan(tape, g, s, donors, selected, cal):
    if set(donors) & set(selected):
        raise ValueError("donor overlap")
    model = Learner()
    rows = []
    pending = {}
    old = {}
    span = {}
    for i, (t, day, now) in enumerate(tape):
        if i >= 20:
            w = g["windows"][i]
            if (
                old.keys() != now.keys()
                or len(now) != 68
                or month(t, -1) != tape[i - 1][0][:7]
            ):
                raise ValueError("unpaired market")
            ms = history(cal, w, 2 if s == "initial" else 1)
            ref = w["reference_month"]
            update(model, pending, cal, ref, day)
            prices = {k: [cal[m][1][k] for m in ms] for k in now}
            batch = pending[t] = {}
            for k in [*donors, *selected]:
                f = now[k]["R"]
                if direction(f) * direction(old[k]["R"]) != -1:
                    continue
                bits = features(old, now, span, prices, donors, k)
                if k in donors:
                    batch[k] = (bits, f)
                else:
                    p = model.predict(bits)
                    flags = ""
                    if p:
                        flags = (
                            ("P" if p[0][2] > 0.5 else "")
                            + ("B" if p[0][1] > 0.5 else "")
                            + ("C" if p[0][2] > 0.5 else "")
                            + ("D" if p[1][2] > 0.5 else "")
                        )
                    rows.append(
                        {
                            "stage": s,
                            "city": k,
                            "origin": t,
                            "issued": day,
                            "month": ref,
                            "h": direction(f),
                            "R": f,
                            "bits": bits,
                            "p": p,
                            "actions": flags,
                            "months": model.months,
                            "last": model.last,
                        }
                    )
        span = {
            k: span.get(k, 0) + 1
            if k in old and direction(v["R"]) * direction(old[k]["R"]) == 1
            else 1
            for k, v in now.items()
        }
        old = now
    return rows


def settle(rows, targets, cal):
    for r in rows:
        t, k = r["origin"], r["city"]
        y = targets[t, k][0]
        f, d = r["R"], r["h"]
        ticks = [cal[m][1][k] for m in periods(t)]
        r.update(
            net=-d * direction(y),
            adverse=adverse(ticks, d),
            truth=list(outcomes(f, y)),
            delta=abs(-f / 2 - y) - abs(f - y),
            half=abs(f / 2 - y) - abs(f - y),
        )


def risk(rows, i):
    groups = defaultdict(list)
    for r in rows:
        if r["p"]:
            groups[r["origin"]].append([(x - r["truth"][i]) ** 2 for x in r["p"][i]])
    if not groups:
        return None

    def means(data):
        return [fsum(col) / len(col) for col in zip(*data, strict=True)]

    return {
        "n": sum(map(len, groups.values())),
        "months": len(groups),
        "row": means([v for batch in groups.values() for v in batch]),
        "month": means([means(batch) for batch in groups.values()]),
    }


def score(seq, keys, targets, rows, prior):
    lookup = {(r["origin"], r["city"]): r["actions"] for r in rows}
    cells = []
    old = {}
    for t, _, now in seq:
        for k in keys:
            f = now[k]["R"]
            turn = direction(f) * direction(old.get(k, 0)) < 0
            old[k] = f
            values = {"R": f, "J": now[k]["J"], "A": f / 2 if turn else f}
            for a in "PBCD":
                values[a] = (
                    (-f / 2 if a in "PB" else f / 2)
                    if a in lookup.get((t, k), "")
                    else f
                )
                if bool(direction(values[a])) != bool(direction(f)):
                    raise ValueError("coverage changed")
            cells.append((t, values, targets[t, k][0]))
    q = {"ledger": rows}
    for tag, j in (("all", 0), ("recent", -70), ("late", -52)):
        start = seq[j][0]
        batch = [(v, y) for t, v, y in cells if t >= start]
        part = [r for r in rows if r["origin"] >= start]
        scores = {}
        for a in "JRAPBCD":
            scores[a] = {
                "hits": sum(direction(v[a]) == direction(y) for v, y in batch),
                "coverage": sum(bool(direction(v[a])) for v, y in batch),
                "mae": fsum(abs(v[a] - y) for v, y in batch) / len(batch),
                "wrong_loss": fsum(
                    abs(v[a] - y) for v, y in batch if direction(v["R"]) != direction(y)
                ),
            }
        for a in "RA":
            if any(prior[tag]["scores"][a][key] != x for key, x in scores[a].items()):
                raise ValueError("unmatched baseline")
        q[tag] = {
            "scores": scores,
            "audit": {a: pressure(part, a, seq[-5][0]) for a in "PB"},
            "risk": [risk(part, i) for i in range(2)],
            "shrinks": {a: sum(a in r["actions"] for r in part) for a in "CD"},
        }
    return q


def accept(q, arm):
    if arm == "P":
        v = q["all"]["risk"][0]
        return passes(q) and v is not None and v["row"][2] < min(v["row"][:2])
    for tag in ("all", "recent"):
        sc = q[tag]["scores"]
        if (
            sc[arm]["mae"] >= min(sc[a]["mae"] for a in "RA")
            or sc[arm]["wrong_loss"] > sc["R"]["wrong_loss"]
        ):
            return False
    return True


def replay(panel, old, cal, parent, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            keys = g["groups"][group]
            pool = "market16" if group == "other48" else "other48"
            seq = tape if group == "primary" else tape[19:]
            rows = plan(tape, g, s, g["groups"][pool], keys, cal)
            targets = labels(g["windows"], cal)
            settle(rows, targets, cal)
            q = z[group] = score(seq, keys, targets, rows, parent[s][group])
            for tag in ("all", "recent", "late"):
                q[tag]["previous"] = reference[s][group][tag]["scores"]["P"]
                for a in "JR":
                    if q[tag]["scores"][a] != reference[s][group][tag]["scores"][a]:
                        raise ValueError("different comparison")
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["local"] = dedup(rows, "B")
            for a in "PCD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
