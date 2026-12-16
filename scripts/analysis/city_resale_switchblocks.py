"""Walk-forward leave-one-year-out forecasts on the monthly switch design."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_entryexit as base
from . import city_resale_switchvalue as prior
from .city_fold_harness import TRAIN, project
from .city_resale_crossfitprice import source_pool
from .city_resale_doubleguard import distinct
from .city_resale_identity import histories


class Blocks(prior.Fit):
    def __init__(self):
        super().__init__()
        self.prefix = [(self.xx.copy(), self.xy.copy(), 0)]
        self.last = None
        self.models = None

    def add(self, t, rows):
        day = date.fromisoformat(t)
        if self.last and add_months(self.last, 1) != day:
            raise ValueError("nonconsecutive block history")
        super().add(t, rows)
        self.last = day
        self.prefix.append((self.xx.copy(), self.xy.copy(), len(self.months)))
        self.models = None

    def refit(self):
        starts = self.prefix[:-12]
        ends = self.prefix[12:]
        n = len(self.months)
        left = min(
            (n - b[2] + a[2] for a, b in zip(starts, ends, strict=True)), default=n
        )
        weights = {}
        if left >= 36:
            xx, xy = [
                np.stack(
                    [
                        self.prefix[-1][i] - b[i] + a[i]
                        for a, b in zip(starts, ends, strict=True)
                    ]
                )
                for i in (0, 1)
            ]
            for key in ("B", "L"):
                idx = list(prior.COLUMNS[key])
                weights[key] = np.linalg.solve(xx[:, idx][:, :, idx], xy[:, idx])
        self.models = (left, weights)

    def evaluate(self, x, previous):
        n, last, values = previous
        if (
            n != len(self.months)
            or last != (self.months[-1] if n else None)
            or self.estimate(x) != values
        ):
            raise ValueError("different full-history fit")
        if self.models is None:
            self.refit()
        left, weights = self.models
        floor = {}
        if weights:
            projections = {}
            for key, coef in weights.items():
                y = np.asarray(x)[list(prior.COLUMNS[key])] @ coef
                projections[key] = np.array(
                    [[round(float(u), 9) for u in row] for row in y]
                )
            projections["avg"] = (projections["B"] + projections["L"]) / 2
            floor = {k: v.min(axis=0).tolist() for k, v in projections.items()}
        return [n, left, {k: values[k] for k in ("B", "L")} if values else None, floor]


def average(values):
    return [(a + b) / 2 for a, b in zip(values["B"], values["L"], strict=True)]


def decide(f, record):
    out = {**f, **dict.fromkeys("BCYPLTR", f["H"])}
    if record is None:
        return out, None
    _, _, full, floor = record
    if not full:
        return out, "cold"
    if f["A"] != f["H"]:
        raise ValueError("unexpected guard intervention")
    y, c = min(full["B"]) > 0, min(full["L"]) > 0
    t = min(average(full)) > 0
    r = bool(floor) and t
    b = r and min(floor["avg"]) > 0
    rules = {
        "Y": y,
        "C": c,
        "T": t,
        "R": r,
        "B": b,
        "P": bool(floor) and y and min(floor["B"]) > 0,
        "L": bool(floor) and c and min(floor["L"]) > 0,
    }
    out.update({k: -f["A"] / 2 for k, on in rules.items() if on})
    if not floor:
        return out, "short"
    return out, "kept" if b else "unstable" if t else "negative"


class Study(prior.Study):
    PAIRS = prior.Study.PAIRS + ("R-H", "R-T")

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        (stage, seq, panels), extra = book
        if stage == "initial":
            for w in rows:
                for k, c in w["cities"].items():
                    f, _ = decide(c["forecast_pct"], None)
                    w["cities"][k] = project(c, f)
            return rows
        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        cal = extra[0][0][0]
        old = {w["origin"]: w["cities"] for w in self.cache[name]["initial"]}
        tape = [
            (
                w["origin"],
                prior.features(old[w["origin"]], w["cities"], clock[w["origin"]], cal),
            )
            for w in rows
        ]
        if name == "market16":
            source, groups, history = self.source
            pools = {"transfer": source_pool(groups, ids)}
        else:
            source, history = cal, tape
            pools = {
                g: {k for k, v in ids.items() if v in TRAIN and v != g}
                for g in set(ids.values())
            }
        fits = {g: Blocks() for g in pools}
        cursor = 0
        for w, (t, batch), end in zip(rows, tape, histories(seq[stage]), strict=True):
            while cursor < end:
                u, train_batch = history[cursor]
                for group, fit in fits.items():
                    fit.add(
                        u,
                        prior.outcomes(source, u, train_batch, pools[group], clock[t]),
                    )
                cursor += 1
            for k, c in w["cities"].items():
                fit = fits["transfer" if name == "market16" else ids[k]]
                record = fit.evaluate(batch[k][1], c["value"]) if k in batch else None
                f, reason = decide(c["forecast_pct"], record)
                w["cities"][k] = {**project(c, f), "block": record, "reason": reason}
        return rows

    @staticmethod
    def audit(rows):
        out = base.audit(rows)
        parts = defaultdict(Counter)
        losses = defaultdict(list)
        records = []
        cities = Counter()
        months = Counter()
        for w in rows:
            t = w["origin"]
            for k, c in w["cities"].items():
                if not c.get("block"):
                    continue
                tag = c["reason"]
                gain = -c["observed_sign"] * c["forecast_sign"]["A"]
                n, left, full, floor = c["block"]
                records.append([t, k, n, left, full, floor, tag, gain])
                parts[tag].update(n=1, net=gain)
                if floor:
                    for key, v in {**full, "avg": average(full)}.items():
                        losses[key].append((v[0] - gain) ** 2 - gain**2)
                if tag == "kept":
                    cities[k] += gain
                    months[t] += gain
        net = sum(cities.values())
        ts = [months[w["origin"]] for w in rows]
        out["blocks"] = {
            "records": records,
            "parts": dict(parts),
            "eligible": len(losses.get("avg", [])),
            "mse_delta": {k: mean(v) for k, v in losses.items()},
            "drop_city": net - max([0, *cities.values()]),
            "drop_origin": net - max([0, *months.values()]),
            "drop_year": net
            - max([0] + [sum(ts[i : i + 12]) for i in range(len(ts) - 11)]),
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
                        for a in "BCYPTLR"
                    ):
                        raise ValueError("modified initial guard")
                    continue
                for period in ("all", "recent"):
                    z = g[period]
                    diff = z["pairs"]["B-H"]
                    v = z["audit"]["blocks"]
                    if (
                        v["parts"].get("kept", {}).get("net", 0) != diff["net"]
                        or v["parts"].get("unstable", {}).get("net", 0)
                        != -z["pairs"]["B-R"]["net"]
                    ):
                        raise ValueError("unaccounted switch")
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    z = g["all"]
                    v = z["audit"]["blocks"]
                    data["checks"][name + "_stable"] = (
                        min(
                            v["drop_city"],
                            v["drop_origin"],
                            v["drop_year"],
                            *(z["pairs"]["B-" + a]["net"] for a in "RYC"),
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
                g["unique"] = {"B": distinct(rows, "B", False)}
                if name != "market52":
                    u = g["unique"]["B"]
                    data["checks"][name + "_unique"] = (
                        min(u["drop_city"], u["drop_month"]) > 0
                        and u["mae_delta_pp"] <= 0
                    )
