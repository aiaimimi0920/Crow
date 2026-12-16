"""Reweight historical six-month mistakes by observable first-month surprises."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import fsum, prod

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_fernfold import panels
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_rollcore import diagnostics, qualifies, snapshot
from .city_resale_rollpath import shrink, state
from .city_resale_streakjoint import calls
from .city_resale_turnfern import periods, settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def mixture(mass, quick):
    _, b, c, e = mass
    p = c + e
    if not p or p == 1 or quick is None:
        return b + e, True
    return quick * e / p + (1 - quick) * b / (1 - p), False


def risk(x, fast, stale, slow):
    d = x[0]
    mass = shrink(slow[x], slow[d])

    def update(tab):
        q = shrink(tab[x], tab[d])[2] if tab[d] else None
        return mixture(mass, q)

    p, fp = update(fast)
    b, fb = update(stale)
    q = Fraction(fast[d][2], fast[d].total()) if fast[d] else None
    c, fc = mixture(shrink(Counter(), slow[d]), q)
    ps = [p, b, c, mass[1] + mass[3]]
    flags = "".join(j for j, v in zip("PBCD", ps, strict=True) if v > Fraction(1, 2))
    return flags, list(map(float, ps)), [fp, fb, fc]


def training(tape, g, s, cal, donors):
    prior = {}
    short = {}
    long = {}
    yield_at = {}
    for i, (t, day, cells) in enumerate(tape[19:], 19):
        ms = history(cal, g["windows"][i], 2 if s == "initial" else 1)
        m = str(ms[-1])[:7]
        prices = {k: [cal[j][1][k] for j in ms[-2:]] for k in donors}
        votes = Counter(direction(prices[k][-1] - 1000) for k in donors)
        prior[t] = {}
        for k in donors:
            if direction(cells[k]["R"]):
                peers = votes - Counter([direction(prices[k][-1] - 1000)])
                prior[t][k] = state(k, cells[k], prices, peers, len(donors) - 1)
        for u in list(prior):
            if month(u, 1) > m:
                continue
            target = periods(u)
            if u not in short:
                if str(cal[target[0]][0]) > day:
                    raise ValueError("first month not released")
                short[u] = {
                    k: (x, 2 * int((cal[target[0]][1][k] - 1000) * x[0] < 0))
                    for k, x in prior[u].items()
                }
            if month(u, 6) >= m:
                continue
            if any(str(cal[j][0]) >= day for j in target):
                raise ValueError("unsettled target")
            long[u] = {}
            for k, (x, e) in short[u].items():
                y = (prod(cal[j][1][k] for j in target) - 10**18) / 10**16
                long[u][k] = x, e + int(direction(y) * x[0] < 0)
            prior.pop(u)
        if len(long) < 12:
            continue
        recent = list(short)[-12:]
        compare = list(long)[-12:]
        if month(recent[-1], 1) != m or month(compare[-1], 7) != m:
            raise ValueError("misaligned windows")
        yield_at[t] = (
            snapshot(short[u] for u in recent),
            snapshot(short[u] for u in compare),
            snapshot(long.values()),
            recent[-1],
            compare[-1],
        )
    return yield_at


def advantage(rows, seq):
    out = {}
    for j in ("B", "prior"):
        monthly = defaultdict(list)
        for r in rows:
            y = int(r["net"] > 0)
            ref = r["p"][1] if j == "B" else r["prior"]
            monthly[r["origin"]].append((ref - y) ** 2 - (r["p"][0] - y) ** 2)
        xs = [fsum(monthly[t]) for t, _, _ in seq]
        pad = [0] * 5 + xs + [0] * 5
        best = max([0] + [fsum(pad[i : i + 6]) for i in range(len(pad) - 5)])
        out[j] = [fsum(xs), fsum(xs) - best]
    return out


def assess(seq, keys, targets, prior, tables, folds, cal):
    rows = []
    for a in prior["ledger"]:
        t, k = a["origin"], a["city"]
        fold = folds.get(k, "full")
        fast, stale, slow, latest, last = tables[fold][t]
        x = tuple(a["state"])
        flags, ps, fallback = risk(x, fast, stale, slow)
        if ps[3] != a["p"][1] or last != a["last"]:
            raise ValueError("changed slow sample")
        if flags and not direction(-a["R"] / 2):
            raise ValueError("lost direction")
        r = {
            key: a[key]
            for key in ("origin", "city", "month", "issued", "stage", "h", "R", "state")
        }
        r.update(
            pool=fold,
            actions=flags,
            p=ps,
            mode="fallback" if any(fallback) else "both",
            fallback=fallback,
            prior=a["p"][0],
            latest=latest,
            last=last,
        )
        rows.append(r)
    settle(rows, targets, cal)
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = evaluate(seq[i:], keys, targets, part)
        for a, b in ("JJ", "RR", "DB"):
            if v["scores"][a] != prior[tag]["scores"][b]:
                raise ValueError("different baseline")
        v["previous"] = prior[tag]["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["study"] = diagnostics(part)
        v["advantage"] = advantage(part, seq[i:])
        v["fallback"] = [sum(r["fallback"][j] for r in part) for j in range(3)]
    return q


def replay(panel, old, cal, previous):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        full = sorted(g["groups"]["other48"])
        tables = {"full": training(tape, g, s, cal, full)}
        folds = {}
        for name, keys in panels(g["groups"]).items():
            if name != "simple":
                tables[name] = training(tape, g, s, cal, sorted(set(full) - set(keys)))
                folds.update(dict.fromkeys(keys, name))
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            z[group] = assess(
                seq, g["groups"][group], targets, previous[s][group], tables, folds, cal
            )
    for group in GROUPS:
        pair = dedup([r for z in out.values() for r in z[group]["ledger"]], "P")
        for z in out.values():
            q = z[group]
            q["paired"] = pair
            z["checks"][group] = qualifies(q) and all(
                min(v) > 0
                for tag in ("all", "recent")
                for v in q[tag]["advantage"].values()
            )
    return out
