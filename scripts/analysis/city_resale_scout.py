"""Online, out-of-group selection of unanimous city triplets."""

from fractions import Fraction
from itertools import combinations
from math import comb

import numpy as np

from .city_deed_limit import TRAIN
from .city_fold_harness import project
from .city_resale_beacon import replay as prepare
from .city_reversal_metrics import paired

ARMS = "NBDFALRE"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def votes(pool, s, now, prior):
    counts = []
    total = plain = eligible = active = all_votes = late = 0
    by = {}
    for k, (qualified, positive) in pool.items():
        v = now[k] == -s
        a = int(qualified.sum())
        b = int((v & qualified).sum())
        if a:
            counts.append(Fraction(b, a))
        by[k] = [a, b]
        total += a
        active += b
        plain += int((v & positive).sum())
        eligible += int(positive.sum())
        all_votes += int(v.sum())
        late += int(((prior[k] == -s) & qualified).sum())
    return {
        "B": 2 * active > total,
        "D": 2 * plain > eligible,
        "F": 2 * all_votes > sum(len(now[k]) for k in pool),
        "A": active > 0,
        "L": 2 * late > total,
        "R": sum(2 * v > 1 for v in counts) >= 2,
        "E": 2 * sum(counts) > len(counts),
    }, by


class Fold:
    def __init__(self, members, exclude):
        self.groups = {k: ks for k, ks in members.items() if k != exclude}
        self.total = {
            k: np.zeros(comb(len(ks), 3), dtype=int) for k, ks in self.groups.items()
        }
        self.best = {k: v.copy() for k, v in self.total.items()}
        self.prefix = []

    def mature(self, cells, signals):
        for k in self.groups:
            for s in (-1, 1):
                gain = sum(
                    -s * cells[j]["observed_sign"]
                    for name, ks in self.groups.items()
                    if k != name
                    for j in ks
                    if cells[j]["eligible"] == s
                )
                self.total[k] += (signals[k] == -s) * gain
        self.prefix.append({k: v.copy() for k, v in self.total.items()})
        if len(self.prefix) >= 6:
            for k, t in self.total.items():
                prev = self.prefix[0][k] if len(self.prefix) > 6 else 0
                self.best[k] = np.maximum(self.best[k], t - prev)
            if len(self.prefix) > 6:
                self.prefix.pop(0)

    def select(self):
        return {k: (t > self.best[k], t > 0) for k, t in self.total.items()}


def advance(clock, history, signals, folds, n, i):
    issue = clock[history[i]["origin"]]["issued_on"]
    while n < i and clock[history[n]["origin"]]["label_ready"] < issue:
        for fold in folds.values():
            fold.mature(history[n]["cities"], signals[n])
        n += 1
    return n


def replay(windows, clock, book, ids, train):
    own, market, members, base = book
    raw = prepare(windows, clock, (own, market), ids, train)
    history = prepare(base, clock, (market, market), ids, train) if base else raw
    if [w["origin"] for w in history] != [w["origin"] for w in raw]:
        raise ValueError("unmatched history calendar")
    folds = {k: Fold(members, k) for k in ({None} if base else {None, *TRAIN})}
    indexes = {
        k: np.array(list(combinations(range(len(ks)), 3))) for k, ks in members.items()
    }
    rows = []
    signals = []
    n = 0
    for i, w in enumerate(raw):
        t = w["origin"]
        marks = next(iter(w["cities"].values()))["votes"]
        now = {
            k: np.array([marks[j] for j in ks])[indexes[k]].sum(1)
            for k, ks in members.items()
        }
        now = {k: np.where(abs(v) == 3, v // 3, 0) for k, v in now.items()}
        signals.append(now)
        n = advance(clock, history, signals, folds, n, i)
        pools = {k: fold.select() for k, fold in folds.items()} if n >= 36 else {}
        cells = {}
        cache = {}
        for k, c in w["cities"].items():
            s = c["eligible"]
            name = ids[k] if ids[k] in TRAIN else None
            value = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, value)
            detail = None
            if pools and s:
                if (name, s) not in cache:
                    cache[name, s] = votes(pools[name], s, now, signals[-2])
                flags, detail = cache[name, s]
                for a, flag in flags.items():
                    if flag:
                        p[a] = -value / 2
            cells[k] = {
                **project(c, p),
                "pool": detail,
                "fold": name or "outside",
                "mature": n,
                "last": history[n - 1]["origin"] if n else None,
            }
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    months = {}
    after = []
    first = None
    for w in rows:
        t = w["origin"][:7]
        cs = list(w["cities"].values())
        changed = [c for c in cs if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]]
        if changed and first is None:
            first = t[:4]
        if first and t[:4] != first:
            after.extend(changed)
        if "mature" not in cs[0]:
            continue
        groups = {
            c["fold"] + ":" + str(c["eligible"]): c["pool"]
            for c in cs
            if c["pool"] is not None
        }
        months[t] = {
            "mature": cs[0]["mature"],
            "last": cs[0]["last"],
            "groups": groups,
            "change": paired(changed, "B", "N"),
        }
    return {"first": first, "after": paired(after, "B", "N"), "months": months}


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "FALR":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["after"] = g["audit"]["after"]["net"] > 0
    return {}
