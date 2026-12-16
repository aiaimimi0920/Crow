"""Learn the incremental information in two consecutive regional sales releases."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import month_counts, summarize
from .city_pmi_once import prices
from .city_resale_identity import histories
from .city_resale_zoneflow import area
from .run_city_buyer_funds import latest

COLS = {
    "B": range(6),
    "C": range(8),
    "L": range(10),
    "S": range(12),
    "P": (*range(8), 10, 11),
    "R": (*range(8), 12, 13, 14, 15),
    "V": (*range(8), 16, 17, 18, 19),
}
CONTROLS = "BCLPRVHT"
PAIRS = (
    tuple("S-" + j for j in "XN" + CONTROLS)
    + tuple(j + "-X" for j in CONTROLS)
    + ("A-N", "X-N")
)


def releases(rows, day, t):
    r = latest(rows, t, day)
    if not r or not r["sales"]:
        return None
    m = r["observation_month"]
    prev = str(add_months(date.fromisoformat(m + "-01"), -1))[:7]
    if prev[:4] != m[:4]:
        return None
    prior = next((v for v in rows if v["observation_month"] == prev), None)
    if (
        not prior
        or not prior["sales"]
        or prior["public_by_day"] >= day
        or prior["sales"].keys() != r["sales"].keys()
    ):
        return None
    return m, r["sales"], prior["sales"]


def pace(now, past, g):
    def norm(n, bound):
        return n / (20 + abs(n)) if abs(n) > bound else 0

    fields = (1, 3)

    def gap(z, j):
        return now[z][j] - now["A"][j]

    def delta(z, j):
        return now[z][j] - past[z][j]

    def values(z):
        return [norm(gap(z, j), 1) for j in fields] + [
            norm(delta(z, j) - delta("A", j), 2) for j in fields
        ]

    order = "ECWN" if "N" in now else "ECW"
    i = order.index(g)
    return (
        [norm(delta("A", j), 1) for j in fields]
        + values(g)
        + values(order[(i + 1) % len(order)])
        + values(order[i - 1])
    )


def features(row, prev, book, pair):
    if not prev or pair is None:
        return {}
    _, now, past = pair
    m = date.fromisoformat(row["reference_month"] + "-01")
    moves = {
        k: direction(prices(book, m, k, 1, row["issued_on"])[0] - 1000) for k in prev
    }
    total = sum(moves.values())
    parts = {g: pace(now, past, g) for g in now if g != "A"}
    out = {}
    for k, c in row["cities"].items():
        x = c["forecast_pct"]["X"]
        s = direction(x)
        if not s:
            continue
        flip = int(prev[k] * s == -1)
        out[k] = [
            1,
            s,
            abs(x) / (1 + abs(x)),
            flip,
            moves[k] * s,
            (total - moves[k]) * s / (len(moves) - 1),
            *(s * v for v in parts[area(k, now)]),
        ]
    return out


class Pool:
    def __init__(self):
        self.n = 0
        self.xx = np.diag([0.0] + [12.0] * 19)
        self.xy = np.zeros((20, 2))
        self.beta = None

    def add(self, batch):
        x, y = map(np.asarray, zip(*batch, strict=True))
        self.xx += x.T @ x / len(x)
        self.xy += x.T @ y / len(x)
        self.n += 1
        self.beta = None

    def predict(self, x):
        if self.n < 36 or not x:
            return None
        if self.beta is None:
            self.beta = {
                j: np.linalg.solve(self.xx[np.ix_(ids, ids)], self.xy[list(ids)])
                for j, ids in COLS.items()
            }
        scores = {}
        for j, ids in COLS.items():
            p, d = np.array(x)[list(ids)] @ self.beta[j]
            scores[j] = [float(np.clip(p, 0, 1)), float(d)]
        return scores


def train(row, groups, allowed, pools):
    batches = defaultdict(list)
    for k, c in row["cities"].items():
        if not c["vector"] or groups[k] not in allowed:
            continue
        x, y = c["forecast_pct"]["X"], c["observed_pct"]
        target = [int(direction(x) == direction(y)), abs(y - x) - abs(y + x / 2)]
        for g in pools:
            if g != groups[k]:
                batches[g].append((c["vector"], target))
    for g, batch in batches.items():
        pools[g].add(batch)


def choose(x, flip, scores):
    f = dict.fromkeys("S" + CONTROLS, x)
    if scores:
        for j, (p, d) in scores.items():
            if p < 0.5 and d > 1e-10:
                f[j] = -x / 2
        if scores["S"][0] < 0.5:
            f["H"] = -x / 2
        if flip:
            f["T"] = f["S"]
    return f


def attach(c, vector=None, pool=None):
    f = c["forecast_pct"]
    est = pool.predict(vector) if pool else None
    calls = choose(f["X"], bool(vector and vector[3]), est)
    return {
        **project(c, {**f, **calls}),
        "vector": vector,
        "est": est,
        "months": pool.n if pool else 0,
    }


def replay(rows, book, groups, allowed, reports):
    pools = {g: Pool() for g in set(groups.values())}
    out = []
    cursor = 0
    prev = {}
    for row, end in zip(rows, histories(rows), strict=True):
        if row["cities"].keys() != groups.keys():
            raise ValueError("unmatched groups")
        while cursor < end:
            train(out[cursor], groups, allowed, pools)
            cursor += 1
        pair = releases(reports, row["issued_on"], row["origin"])
        feat = features(row, prev, book, pair)
        cs = {
            k: attach(c, feat.get(k), pools[groups[k]])
            for k, c in row["cities"].items()
        }
        prev = {k: c["forecast_sign"]["X"] for k, c in cs.items()}
        out.append({**row, "cities": cs, "report": pair[0] if pair else None})
    return out


def subset(rows, index):
    out = []
    for row in rows:
        t = row["origin"]
        if t in index:
            shared = index[t]
            out.append(
                {
                    **row,
                    "cities": {k: shared["cities"][k] for k in row["cities"]},
                    "report": shared["report"],
                }
            )
        elif t < min(index):
            out.append(
                {
                    **row,
                    "cities": {k: attach(c) for k, c in row["cities"].items()},
                    "report": None,
                }
            )
        else:
            raise ValueError("missing common month")
    return out


def audit(rows):
    by = defaultdict(list)
    monthly = []
    tape = []
    scores = []
    cities = Counter()
    reports = Counter()
    net = []
    for w in rows:
        group = []
        value = 0
        for k, c in w["cities"].items():
            if not c["est"]:
                continue
            f = c["forecast_sign"]
            hit = int(f["X"] == c["observed_sign"])
            err = {j: (p - hit) ** 2 for j, (p, _) in c["est"].items()}
            by["all"].append(err)
            by["flip" if c["vector"][3] else "steady"].append(err)
            group.append(err)
            scores.append([w["origin"], k, c["months"], c["vector"], c["est"]])
            if f["S"] != f["X"]:
                gain = f["S"] * c["observed_sign"]
                value += gain
                cities[k] += gain
                reports[w["report"]] += gain
                tape.append([w["issued_on"], w["report"], k, w["origin"], gain, f["X"]])
        net.append(value)
        monthly.append([len(group), *(sum(d[j] for d in group) for j in COLS)])
    summary = {
        g: {"n": len(seq), "loss": {j: mean(d[j] for d in seq) for j in COLS}}
        for g, seq in by.items()
    }
    active = [r for r in monthly if r[0]]
    avg = (
        {j: mean(r[i] / r[0] for r in active) for i, j in enumerate(COLS, 1)}
        if active
        else {}
    )
    ci = {}
    for length in (12, 24):
        draws = month_counts(tuple(w["origin"] for w in rows), length) @ np.asarray(
            monthly
        )
        d = draws[draws[:, 0] > 0]
        ci[length] = {
            "valid": len(d),
            "bounds": {
                j: np.quantile((d[:, 4] - d[:, i]) / d[:, 0], [0.025, 0.975]).tolist()
                for i, j in enumerate(COLS, 1)
                if j != "S"
            }
            if len(d)
            else {},
        }
    total = sum(net)
    return {
        "ledger": tape,
        "scores": scores,
        "n_reports": sum(w["report"] is not None for w in rows),
        "brier": summary,
        "monthly": avg,
        "intervals": ci,
        "stress": {
            "outside": sum(v for m, v in reports.items() if not m.startswith("2023")),
            "drop_city": total - max([0, *cities.values()]),
            "drop_report": total - max([0, *reports.values()]),
            "drop12": total
            - max([0] + [sum(net[i : i + 12]) for i in range(len(net) - 11)]),
        },
    }


def evaluate(rows, prior):
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][j] != prior[tag]["scores"][j] for j in "NAX"):
            raise ValueError("unmatched parent scores")
        out[tag] = {**z, "audit": audit(seq)}
    return out


def accepted(results):
    for tag in ("all", "recent"):
        for key in ("S-X", "S-N"):
            p = results[tag]["pairs"][key]
            if p["net"] <= 0 or p["mae_delta_pp"] > 1e-10:
                return False
        all_rows = results[tag]["audit"]["brier"].get("all")
        if not all_rows or any(
            all_rows["loss"]["S"] >= all_rows["loss"][k] for k in "BCLRV"
        ):
            return False
    full = results["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"]["stress"].values()) > 0
        and results["unique"]["net"] > 0
        and all(
            ci["bounds"] and ci["bounds"]["L"][1] < 0
            for ci in full["audit"]["intervals"].values()
        )
        and min(v["S-X"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
    )
