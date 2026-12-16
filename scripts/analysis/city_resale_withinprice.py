"""Separate city deviations from the common reversal rate for each call direction."""

from collections import defaultdict
from datetime import date
from math import tanh

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_callbreadth as prior
from . import city_resale_callresolution as resolution
from . import city_resale_pricequantile as base
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_erroranalog import membership
from .city_resale_identity import histories
from .city_resale_localnoise import audit as risk_audit
from .city_resale_localnoise import features
from .city_resale_pairrisk import market_at
from .city_resale_peerodds import reconcile as reconcile_risk
from .city_resale_peerodds import settle


def price_path(seq, s):
    return tuple(
        tanh(s * (sum(v) - 1000 * len(v)) / (5 * len(v)))
        for v in (seq[-1:], seq[-3:], seq[:3])
    )


def batch_at(cells, pair, ref, ids, m, issued):
    cal, new = pair
    if add_months(m, -38) < max(min(cal), min(ref)):
        return {}
    market = market_at(ref, m, issued)
    votes = prior.breadth(cells, ids)
    batch = {}
    for k, c in cells.items():
        s = c["forecast_sign"]["A"]
        if not s:
            continue
        x = features(c, market, (0, 0))[:6]
        group = [s * v for v in votes[ids[k]]]
        used, fresh = (
            price_path(prices(book, m, k, 6, issued), s) for book in (cal, new)
        )
        batch[k] = (*x, *group, x[2], *used, *fresh)
    return batch


def centers(x):
    means = np.empty_like(x, dtype=float)
    for side in (-1, 1):
        mask = x[:, 1] == side
        if mask.any():
            means[mask] = x[mask].mean(axis=0)
    return means


class Fit(prior.Fit):
    def __init__(self):
        super().__init__()
        self.common = 6 * np.eye(7)
        self.common[0, 0] = 0
        self.local = 6 * np.eye(7)
        self.common_y = np.zeros(7)
        self.local_y = np.zeros(7)

    def update(self, pairs):
        if not pairs:
            return
        super().update([(row[:9], y) for row, y in pairs])
        x, y = map(np.asarray, zip(*pairs, strict=True))
        avg = centers(np.column_stack((x, y)))
        common = avg[:, :7]
        local = x[:, 9:] - avg[:, 9:-1]
        self.common += common.T @ common / len(y)
        self.common_y += common.T @ avg[:, -1] / len(y)
        self.local += local.T @ local / len(y)
        self.local_y += local.T @ (y - avg[:, -1]) / len(y)

    def model(self):
        ctrl = super().model()
        if ctrl is None:
            return None
        return {
            "C": ctrl["C"],
            "Y": ctrl["Y"],
            "R": ctrl["B"],
            "H": np.linalg.solve(self.common, self.common_y),
            "B": np.linalg.solve(self.local, self.local_y),
            "P": np.linalg.solve(self.local[:4, :4], self.local_y[:4]),
        }


def estimate(model, x, avg):
    raw = {
        a: x[list(prior.COLUMNS[key])] @ model[a]
        for a, key in (("C", "C"), ("Y", "Y"), ("R", "B"))
    }
    raw["H"] = avg[:7] @ model["H"]
    delta = x[9:] - avg[9:]
    for a in "BP":
        raw[a] = raw["H"] + delta[: len(model[a])] @ model[a]
    return {a: min(1.0, max(0.0, float(v))) for a, v in raw.items()}


def decide(c, scores):
    f = c["forecast_pct"]
    a = f["A"]
    out = dict.fromkeys(prior.Study.ARMS, a)
    out.update(N=f["N"], D=f["D"])
    if scores:
        changes = {arm: p > 0.5 for arm, p in scores.items()}
        changes["L"] = changes["B"] and not changes["H"]
        changes["T"] = changes["B"] and a * (c["ticks"][1] - 1000) < 0
        out.update({arm: -a / 2 for arm, on in changes.items() if on})
    return out


def audit(rows):
    out = risk_audit(rows)
    parts = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if not c.get("odds"):
                continue
            flags = c["odds"]
            cross = flags["B"] > 0.5
            old = flags["H"] > 0.5
            if cross or old:
                tag = "both" if cross and old else "added" if cross else "removed"
                parts[tag].append(c)
    out["local_actions"] = {k: prior.tally(cells) for k, cells in parts.items()}
    return out


class Study(prior.Study):
    audit = staticmethod(audit)
    fit_type = Fit
    design = staticmethod(batch_at)
    estimate = staticmethod(estimate)
    decide = staticmethod(decide)

    def replay(self, windows, clock, book, ids, train):
        rows = base.replay(windows, clock, book, ids, train)
        pair = book[1][0][0]
        cal = pair[0]
        ref = self.refs[id(cal)]
        pools = membership(ids, train)
        fits = {g: self.fit_type() for g in pools}
        schedule = [clock[w["origin"]] for w in rows]
        batches = []
        cursor = 0
        for w, info, end in zip(rows, schedule, histories(schedule), strict=True):
            issued = info["issued_on"]
            m = date.fromisoformat(info["reference_month"] + "-01")
            while cursor < end:
                old_t, old = batches[cursor]
                if old:
                    for g, pool in pools.items():
                        fits[g].update(settle(cal, old_t, old, pool, m, issued))
                cursor += 1
            models = {g: f.model() for g, f in fits.items()}
            cells = w["cities"]
            batch = self.design(cells, pair, ref, ids, m, issued)
            scores = {}
            if batch:
                x = np.asarray(list(batch.values()))
                for k, v, avg in zip(batch, x, centers(x), strict=True):
                    model = models[ids[k]]
                    if model is not None:
                        scores[k] = self.estimate(model, v, avg)
            for k, c in cells.items():
                p = scores.get(k)
                cells[k] = {
                    **project(c, self.decide(c, p)),
                    "odds": p,
                    "issued": issued,
                    "trained": fits[ids[k]].n,
                }
            batches.append((w["origin"], batch))
        return rows


def reconcile(result, parent, books):
    reconcile_risk(result)
    resolution.analyze(result, books)
    for stage, data in result.items():
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                for period in ("all", "recent"):
                    prior_odds = parent[stage][section][name][period]["audit"]["odds"]
                    audit = g[period]["audit"]
                    odds = audit["odds"]
                    for a, b in zip(
                        odds["records"], prior_odds["records"], strict=True
                    ):
                        if (
                            a[:5] != b[:5]
                            or a[6:] != b[6:]
                            or any(abs(a[5][k] - b[5][k]) > 1e-10 for k in "CY")
                        ):
                            raise ValueError("unmatched control scores")
                    parts = audit["local_actions"]
                    added = parts.get("added", {}).get("net", 0)
                    removed = parts.get("removed", {}).get("net", 0)
                    if added - removed != g[period]["pairs"]["B-H"]["net"]:
                        raise ValueError("unmatched local intervention")
                if name in ("joint", "market16"):
                    z = g["all"]
                    scores = z["audit"]["odds"]["resolution_stage"]["all"]["same"][
                        "scores"
                    ]
                    data["checks"][name + "_local_value"] = (
                        scores["B"]["within"] < scores["Y"]["within"]
                        and z["pairs"]["B-Y"]["net"] > 0
                    )
