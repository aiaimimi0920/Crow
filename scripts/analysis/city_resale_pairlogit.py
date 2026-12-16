"""Allocate a fixed common reversal risk by within-month conditional odds."""

from datetime import date
from math import log, log1p

import numpy as np

from . import city_resale_callresolution as resolution
from . import city_resale_crossfitprice as transfer
from . import city_resale_withinprice as prior
from .city_fold_harness import project
from .city_resale_erroranalog import membership
from .city_resale_identity import histories
from .city_resale_peerodds import settle


def sigmoid(z):
    return np.exp(-np.logaddexp(0, -z))


def contrasts(pairs):
    if not pairs:
        return
    x, y = map(np.asarray, zip(*pairs, strict=True))
    for side in (-1, 1):
        block = x[:, 1] == side
        z = x[block, 9:]
        labels = y[block]
        pos, neg = z[labels == 1], z[labels == 0]
        if len(pos) and len(neg):
            d = (pos[:, None] - neg).reshape(-1, z.shape[1])
            yield d, np.full(len(d), 1 / (len(x) * len(z)))


def logit(x, w):
    beta = np.zeros(x.shape[1])
    for _ in range(32):
        p = sigmoid(-x @ beta)
        grad = 0.75 * beta - x.T @ (w * p)
        if max(abs(grad)) < 1e-10:
            return beta
        curvature = w * p * (1 - p)
        hess = 0.75 * np.eye(len(beta)) + x.T @ (curvature[:, None] * x)
        beta -= np.linalg.solve(hess, grad)
    raise ValueError("unconverged conditional odds")


def anchor(logits, h):
    if h in (0, 1) or np.ptp(logits) == 0:
        return np.full(len(logits), h, dtype=float)
    intercept = log(h) - log1p(-h)
    low, high = intercept - max(logits), intercept - min(logits)
    for _ in range(60):
        mid = (low + high) / 2
        p = sigmoid(logits + mid)
        if p.mean() < h:
            low = mid
        else:
            high = mid
    if not abs(p.mean() - h) < 1e-12:
        raise ValueError("unbalanced conditional probabilities")
    return p


class Fit:
    def __init__(self):
        self.n = 0
        self.rows = []

    def update(self, pairs):
        if pairs:
            self.n += 1
            self.rows.extend(contrasts(pairs))

    def model(self):
        if self.n < 36:
            return None
        if not self.rows:
            return {"B": np.zeros(7), "P": np.zeros(4)}
        x, w = (np.concatenate(seq) for seq in zip(*self.rows, strict=True))
        return {"B": logit(x, w), "P": logit(x[:, :4], w)}


def allocate(cells, batch, groups, fits):
    for group, fit in fits.items():
        keys = [k for k in cells if groups[k] == group]
        if any(cells[k]["trained"] != fit.n for k in keys):
            raise ValueError("different allocation history")
        model = fit.model()
        if model is None:
            continue
        for side in (-1, 1):
            panel = [k for k, x in batch.items() if x[1] == side]
            selected = [(i, k) for i, k in enumerate(panel) if groups[k] == group]
            if not selected:
                continue
            (h,) = {cells[k]["odds"]["H"] for _, k in selected}
            z = np.asarray([batch[k][9:] for k in panel])
            values = {
                arm: anchor(z[:, : len(beta)] @ beta, h) for arm, beta in model.items()
            }
            for i, k in selected:
                c = cells[k]
                old = c["odds"]
                p = {
                    **old,
                    "R": old["B"],
                    **{a: float(v[i]) for a, v in values.items()},
                }
                cells[k] = {**project(c, prior.decide(c, p)), "odds": p}


class Study(transfer.Study):
    def replay(self, windows, clock, book, ids, train):
        pair = book[1][0][0]
        cal = pair[0]
        source = self.cache.get(book[0][0])
        rows = super().replay(windows, clock, book, ids, train)
        if cal is self.source:
            groups = ids
            pools = membership(ids, train)
            tape = []
        else:
            source_ids, tape = source
            groups = dict.fromkeys(ids, "external")
            pools = {"external": transfer.source_pool(source_ids, ids)}
        fits = {g: Fit() for g in pools}
        schedule = [clock[w["origin"]] for w in rows]
        cursor = 0
        for w, info, end in zip(rows, schedule, histories(schedule), strict=True):
            issued = info["issued_on"]
            m = date.fromisoformat(info["reference_month"] + "-01")
            while cursor < end:
                old_t, old = tape[cursor]
                if old:
                    for g, pool in pools.items():
                        fits[g].update(settle(self.source, old_t, old, pool, m, issued))
                cursor += 1
            cells = w["cities"]
            batch = prior.batch_at(cells, pair, self.refs[id(cal)], ids, m, issued)
            if cal is self.source:
                tape.append((w["origin"], batch))
            allocate(cells, batch, groups, fits)
        return rows


def reconcile(result, parent, books):
    prior.reconcile(result, parent, books)
    both = []
    for stage in ("initial", "revision"):
        current = result[stage]
        checks = current["checks"]
        for name, g in (current["results"] | current["transfer"]).items():
            old = (parent[stage]["results"] | parent[stage]["transfer"])[name]
            for period in ("all", "recent"):
                u, v = (p[period]["audit"]["odds"]["records"] for p in (g, old))
                if any(
                    a[5]["H"] != b[5]["H"] or a[5]["R"] != b[5]["B"]
                    for a, b in zip(u, v, strict=True)
                ):
                    raise ValueError("unmatched common risk")
                pair = g[period]["pairs"]["B-R"]
                loss = sum((r[4] - r[5]["B"]) ** 2 - (r[4] - r[5]["R"]) ** 2 for r in u)
                main = name in ("joint", "market16")
                checks[name + "_" + period + "_relative"] = (
                    loss < 0 and pair["net"] > 0
                    if main
                    else loss <= 0 and pair["net"] >= 0
                ) and pair["mae_delta_pp"] <= 0
        odds = current["transfer"]["market16"]["all"]["audit"]["odds"]
        rows = odds["records"]
        both.extend(rows)
        report = {"stage": transfer.breakdown(rows, books[1])}
        if stage == "revision":
            report["first"] = transfer.breakdown(resolution.first(both), books[1])
        odds["folds"] = report
        checks["transfer_ranks"] = all(
            bool(r["auc"]) and r["auc"]["B"] > max(0.5, r["auc"]["R"])
            for sample in report.values()
            for period in sample.values()
            for r in period.values()
        )
