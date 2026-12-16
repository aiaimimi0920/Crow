"""Cross-fit the small panel with a single out-of-market price model."""

from collections import defaultdict
from datetime import date
from itertools import product
from math import fsum

import numpy as np

from . import city_resale_callresolution as resolution
from . import city_resale_withinprice as prior
from .city_fold_harness import CITIES_NEW, NEW, TRAIN, project
from .city_resale_identity import histories
from .city_resale_peerodds import settle

ARMS = "BPHRC"
FOLD = {k: i for i, group in enumerate((CITIES_NEW, NEW)) for k in group}


def source_pool(ids, target):
    pool = {k for k, g in ids.items() if g in TRAIN}
    if ids.keys() & target.keys() or len(pool) != 36:
        raise ValueError("unexpected transfer panel")
    return pool


def roll(tape, cal, pool, clock):
    fit = prior.Fit()
    cursor = 0
    schedule = [clock[t] for t, _ in tape]
    for info, end in zip(schedule, histories(schedule), strict=True):
        m = date.fromisoformat(info["reference_month"] + "-01")
        while cursor < end:
            t, features = tape[cursor]
            if features:
                fit.update(settle(cal, t, features, pool, m, info["issued_on"]))
            cursor += 1
        yield info["origin"], fit.n, fit.model()


def transfer(cells, batch, model, n):
    if any(c["trained"] != n for c in cells.values()):
        raise ValueError("different source training clock")
    if not batch or model is None:
        if any(c["odds"] is not None for c in cells.values()):
            raise ValueError("changed transfer coverage")
        return
    x = np.asarray(list(batch.values()))
    for k, v, avg in zip(batch, x, prior.centers(x), strict=True):
        c = cells[k]
        scores = c["odds"]
        candidate = prior.estimate(model, v, avg)
        p = {**scores, "R": scores["B"], **{a: candidate[a] for a in "BHP"}}
        cells[k] = {**project(c, prior.decide(c, p)), "odds": p}


class Study(prior.Study):
    def __init__(self, books):
        super().__init__(books)
        self.source = books[0]
        self.cache = {}

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        pair = book[1][0][0]
        cal = pair[0]
        stage, _, context = book[0]

        def batch(w):
            info = clock[w["origin"]]
            m = date.fromisoformat(info["reference_month"] + "-01")
            return prior.batch_at(
                w["cities"], pair, self.refs[id(cal)], ids, m, info["issued_on"]
            )

        if cal is self.source:
            if windows is context["current"]:
                if stage in self.cache:
                    raise ValueError("duplicate source stage")
                self.cache[stage] = (ids, [(w["origin"], batch(w)) for w in rows])
            for w in rows:
                for k, c in w["cities"].items():
                    f = c["forecast_pct"]
                    p = c["odds"]
                    cells = w["cities"]
                    cells[k] = {
                        **project(c, {**f, "R": f["B"]}),
                        "odds": {**p, "R": p["B"]} if p else None,
                    }
            return rows

        if ids.keys() != FOLD.keys() or stage not in self.cache:
            raise ValueError("missing matched source panel")
        source_ids, tape = self.cache.pop(stage)
        pool = source_pool(source_ids, ids)
        for w, (t, n, model) in zip(
            rows, roll(tape, self.source, pool, clock), strict=True
        ):
            if t != w["origin"]:
                raise ValueError("unaligned transfer month")
            transfer(w["cities"], batch(w), model, n)
        return rows


def ranking(checked, within):
    groups = defaultdict(list)
    for r in checked:
        groups[r[0], r[6]].append(r)
    count = 0
    months = defaultdict(list)
    for (t, _), g in groups.items():
        scores = dict.fromkeys(ARMS, 0)
        pairs = 0
        for a, b in product([r for r in g if r[4]], [r for r in g if not r[4]]):
            if abs(a[7] - b[7]) > 1 or (FOLD[a[1]] == FOLD[b[1]]) != within:
                continue
            pairs += 1
            for arm in ARMS:
                x, y = a[5][arm], b[5][arm]
                scores[arm] += (x > y) + 0.5 * (x == y)
        if pairs:
            count += pairs
            months[t].append({a: v / pairs for a, v in scores.items()})
    return {
        "n": count,
        "months": len(months),
        "auc": {
            a: fsum(fsum(v[a] for v in group) / len(group) for group in months.values())
            / len(months)
            for a in ARMS
        }
        if months
        else None,
    }


def breakdown(records, cal):
    checked = list(resolution.validate(records, cal))
    return {
        period: {
            name: ranking(rows, same)
            for name, same in (("within", True), ("across", False))
        }
        for period, rows in (
            ("all", checked),
            ("without_2021", [r for r in checked if r[0][:4] != "2021"]),
        )
    }


def reconcile(results, parent, books):
    prior.reconcile(results, parent, books)
    both = []
    for stage in ("initial", "revision"):
        current = results[stage]
        for name, g in (current["results"] | current["transfer"]).items():
            old = (parent[stage]["results"] | parent[stage]["transfer"])[name]
            for period in ("all", "recent"):
                u, v = (p[period]["audit"]["odds"]["records"] for p in (g, old))
                for a, b in zip(u, v, strict=True):
                    if a[5]["R"] != b[5]["B"] or (
                        name != "market16" and any(a[5][j] != b[5][j] for j in "BHP")
                    ):
                        raise ValueError("different transfer control")
        z = current["transfer"]["market16"]["all"]
        odds = z["audit"]["odds"]
        rows = odds["records"]
        both.extend(rows)
        report = {"stage": breakdown(rows, books[1])}
        if stage == "revision":
            report["first"] = breakdown(resolution.first(both), books[1])
        odds["folds"] = report
        checks = current["checks"]
        checks["transfer_ranks"] = all(
            bool(r["auc"]) and r["auc"]["B"] > max(0.5, r["auc"]["R"])
            for sample in report.values()
            for period in sample.values()
            for r in period.values()
        )
        pair = z["pairs"]["B-R"]
        loss = fsum((r[4] - r[5]["B"]) ** 2 - (r[4] - r[5]["R"]) ** 2 for r in rows)
        checks["transfer_gain"] = (
            pair["net"] > 0 and pair["mae_delta_pp"] <= 0 and loss < 0
        )
