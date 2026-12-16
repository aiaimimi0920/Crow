"""Cross-fit the two realized payoffs of withdrawing an update, on switches only."""

from collections import Counter
from datetime import date
from math import fsum, prod, tanh

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_doubleguard as guard
from . import city_resale_entryexit as base
from .city_direction import direction
from .city_fold_harness import TRAIN, project
from .city_pmi_once import prices
from .city_resale_crossfitprice import source_pool
from .city_resale_identity import histories
from .city_reversal_metrics import paired
from .run_city_early_cross import cold

COLUMNS = {
    "B": tuple(range(11)),
    "Y": tuple(range(4)),
    "P": tuple(range(9)),
    "L": (0, 1, 2, 3, 9, 10),
}


def features(old, new, info, cal):
    sums = [
        sum(direction(c["forecast_pct"]["A"]) for c in batch.values())
        for batch in (old, new)
    ]
    m = date.fromisoformat(info["reference_month"] + "-01")
    batch = {}
    for k, c in new.items():
        prev, now = old[k]["forecast_pct"], c["forecast_pct"]
        a = now["A"]
        s = direction(a)
        if direction(prev["A"]) * s != -1:
            continue
        tape = prices(cal, m, k, 4, info["issued_on"])
        x = (
            1,
            s,
            tanh(abs(prev["A"])),
            tanh(abs(a)),
            s * direction(cold(tape[:3])),
            s * direction(cold(tape[1:])),
            s * direction(prev["N"]),
            s * direction(now["N"]),
            s * direction(c["ticks"][1] - 1000),
            (s * sums[0] + 1) / (len(old) - 1),
            (s * sums[1] - 1) / (len(new) - 1),
        )
        batch[k] = (a, x)
    return batch


def outcomes(source, t, batch, pool, info):
    end = add_months(date.fromisoformat(t).replace(day=1), 6)
    if str(end)[:7] >= info["reference_month"] or any(
        source[add_months(end, -i)]["public_by_day"] >= info["issued_on"]
        for i in range(6)
    ):
        raise ValueError("unavailable switch outcome")
    rows = []
    for k, (a, x) in batch.items():
        if k not in pool:
            continue
        y = (prod(prices(source, end, k, 6)) - 10**18) / 10**16
        rows.append((x, (-direction(y) * direction(a), abs(a - y) - abs(-a / 2 - y))))
    return rows


class Fit:
    def __init__(self):
        self.months = []
        self.xx = 6 * np.eye(11)
        self.xx[0, 0] = 0
        self.xy = np.zeros((11, 2))

    def add(self, t, rows):
        if not rows:
            return
        x, y = map(np.asarray, zip(*rows, strict=True))
        self.xx += x.T @ x / len(rows)
        self.xy += x.T @ y / len(rows)
        self.months.append(t)

    def estimate(self, x):
        if len(self.months) < 36:
            return None
        values = {}
        for arm, idx in COLUMNS.items():
            coef = np.linalg.solve(self.xx[np.ix_(idx, idx)], self.xy[list(idx)])
            values[arm] = [round(float(v), 9) for v in np.asarray(x)[list(idx)] @ coef]
        return values


def decide(f, values):
    a = f["A"]
    out = dict.fromkeys(guard.ARMS, f["B"])
    out.update(A=a, N=f["N"], D=f["D"], R=f["R"])
    if values is not None:
        if f["B"] != a:
            raise ValueError("guard already acted on a switch")
        for arm, v in values.items():
            if min(v) > 0:
                out[arm] = -a / 2
        if values["B"][0] > 0:
            out.update(C=-a / 2, T=a / 2)
    return out


class Study(guard.Study):
    PAIRS = base.Study.PAIRS
    extra_checks = staticmethod(base.Study.extra_checks)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        (stage, seq, panels), extra = book
        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        cal = extra[0][0][0]
        if stage == "initial":
            for w in rows:
                for k, c in w["cities"].items():
                    w["cities"][k] = {
                        **project(c, decide(c["forecast_pct"], None)),
                        "switch": None,
                    }
            return rows
        old = {w["origin"]: w["cities"] for w in self.cache[name]["initial"]}
        tape = [
            (
                w["origin"],
                features(old[w["origin"]], w["cities"], clock[w["origin"]], cal),
            )
            for w in rows
        ]
        if name == "market52":
            self.source = (cal, ids, tape)
        if name == "market16":
            source, groups, history = self.source
            pools = {"transfer": source_pool(groups, ids)}
        else:
            source, history = cal, tape
            pools = {
                g: {k for k, v in ids.items() if v in TRAIN and v != g}
                for g in set(ids.values())
            }
        fits = {g: Fit() for g in pools}
        if [t for t, _ in history] != [w["origin"] for w in seq[stage]] or [
            t for t, _ in history
        ] != [t for t, _ in tape]:
            raise ValueError("misaligned source history")
        cursor = 0
        for w, (t, batch), end in zip(rows, tape, histories(seq[stage]), strict=True):
            while cursor < end:
                prior, train_batch = history[cursor]
                for group, fit in fits.items():
                    fit.add(
                        prior,
                        outcomes(source, prior, train_batch, pools[group], clock[t]),
                    )
                cursor += 1
            for k, c in w["cities"].items():
                fit = fits["transfer" if name == "market16" else ids[k]]
                scores = fit.estimate(batch[k][1]) if k in batch else None
                f = decide(c["forecast_pct"], scores)
                ev = (
                    (len(fit.months), fit.months[-1] if fit.months else None, scores)
                    if k in batch
                    else None
                )
                w["cities"][k] = {**project(c, f), "switch": None, "value": ev}
        return rows

    @staticmethod
    def audit(rows):
        out = base.audit(rows)
        records = []
        gains = []
        cities, months = Counter(), Counter()
        cold_start = []
        positive = []
        for w in rows:
            for k, c in w["cities"].items():
                if c.get("value") is None:
                    continue
                n, last, scores = c["value"]
                t = w["origin"]
                gain = -c["observed_sign"] * c["forecast_sign"]["A"]
                records.append([t, k, n, last, scores, gain])
                if scores is None:
                    cold_start.append(gain)
                    continue
                v = scores["B"][0]
                gains.append((v - gain) ** 2 - gain**2)
                if v > 0:
                    positive.append(c)
                if c["forecast_sign"]["B"] != c["forecast_sign"]["H"]:
                    cities[k] += gain
                    months[t] += gain
        net = sum(cities.values())
        out["value"] = {
            "records": records,
            "scored": len(gains),
            "mse_delta": fsum(gains) / len(gains) if gains else None,
            "positive": paired(positive, "C", "H"),
            "cold_n": len(cold_start),
            "cold_net": sum(cold_start),
            "drop_city": net - max([0, *cities.values()]),
            "drop_origin": net - max([0, *months.values()]),
        }
        return out


def reconcile(result, parent, proxy):
    for stage, data in result.items():
        data["checks"]["source_risk"] = parent[stage]["checks"]["source_risk"]
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                if stage == "initial":
                    if any(
                        g["all"]["scores"][a] != g["all"]["scores"]["H"]
                        for a in "BCYPTL"
                    ):
                        raise ValueError("modified initial guard")
                    continue
                for period in ("all", "recent"):
                    z = g[period]
                    diff = z["pairs"]["B-H"]
                    v = z["audit"]["value"]
                    if any(
                        v["positive"][field] != z["pairs"]["C-H"][field]
                        for field in ("gained", "lost")
                    ):
                        raise ValueError("positive forecasts mismatch")
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    z = g["all"]
                    v = z["audit"]["value"]
                    data["checks"][name + "_skill"] = (
                        v["scored"] > 0
                        and v["mse_delta"] < 0
                        and min(
                            v["drop_city"],
                            v["drop_origin"],
                            *(z["pairs"]["B-" + a]["net"] for a in "YPL"),
                        )
                        > 0
                    )
                rows = [
                    r
                    for v in result.values()
                    for r in v[section][name]["all"]["audit"]["switches"]["records"]
                ]
                if name == "primary":
                    for seq in proxy[name].values():
                        for w in seq["windows"][:-156]:
                            rows.extend(
                                [
                                    w["issued_on"],
                                    k,
                                    w["reference_month"],
                                    w["origin"],
                                    "",
                                    0,
                                    0,
                                    None,
                                ]
                                for k in w["cities"]
                            )
                if len(rows) != 2 * g["all"]["pairs"]["B-A"]["n"]:
                    raise ValueError("incomplete issuance ledger")
                g["unique"] = {"B": guard.distinct(rows, "B", False)}
                if name != "market52":
                    u = g["unique"]["B"]
                    data["checks"][name + "_unique"] = (
                        min(u["drop_city"], u["drop_month"]) > 0
                        and u["mae_delta_pp"] <= 0
                    )
