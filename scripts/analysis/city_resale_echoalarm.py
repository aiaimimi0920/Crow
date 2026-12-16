"""Cross-fit spaced historical analogues when both local signals support the call."""

from collections import Counter, defaultdict
from datetime import date
from math import fsum, lcm, tanh

import numpy as np

from . import city_resale_entryexit as base
from . import city_resale_silentturn as prior
from . import city_resale_switchwave as wave
from .city_direction import direction
from .city_fold_harness import TRAIN, project
from .city_pmi_once import prices
from .city_resale_crossfitprice import source_pool
from .city_resale_doubleguard import distinct
from .city_resale_identity import histories
from .city_resale_switchvalue import outcomes


def features(old, new, info, books):
    m = date.fromisoformat(info["reference_month"] + "-01")
    ticks = {
        k: [v for cal in books for v in prices(cal, m, k, 2, info["issued_on"])]
        for k in new
    }
    totals = [
        sum(direction(v - 1000) for v in column)
        for column in zip(*ticks.values(), strict=True)
    ]
    batch = {}
    for k, c in new.items():
        if c["silent"][0] != "++":
            continue
        a0 = old[k]["forecast_pct"]["A"]
        a = c["forecast_pct"]["A"]
        if a != c["forecast_pct"]["H"] or a0 * a <= 0:
            raise ValueError("unexpected confirmed call")
        s = direction(a)
        v = ticks[k]
        peers = [
            s * (t - direction(q - 1000)) / (len(new) - 1)
            for t, q in zip(totals, v, strict=True)
        ]
        batch[k] = (
            a,
            (
                *peers,
                tanh(abs(a0)),
                tanh(abs(a)),
                *(s * tanh((z - 1000) / 5) for z in [v[0], v[1], v[3]]),
            ),
        )
    return batch


def select(order, months, gap):
    keep = []
    for i in order:
        if all(abs(months[i] - months[j]) >= gap for j in keep):
            keep.append(int(i))
            if len(keep) == 5:
                return keep
    return []


class Analogues:
    def __init__(self, source_n, target_n):
        self.scale = lcm(source_n - 1, target_n - 1)
        self.months = []
        self.keys = []
        self.data = []
        self.rates = []
        self.matrix = None

    def add(self, t, keys, rows):
        if not rows:
            return
        d = date.fromisoformat(t)
        serial = 12 * d.year + d.month
        if self.months and serial <= self.months[-1]:
            raise ValueError("noncausal analogue dates")
        if keys != sorted(keys) or len(keys) != len(rows):
            raise ValueError("unaligned city order")
        self.months.append(serial)
        self.keys.append([(t, k) for k in keys])
        self.data.append(rows)
        self.rates.append(sum(pay[0] > 0 for _, pay in rows) / len(rows))
        self.matrix = None

    def score(self, x):
        if len(self.months) < 36:
            return None
        if self.matrix is None:
            self.matrix = np.full(
                (len(self.months), max(map(len, self.data)), 9), np.inf
            )
            for i, rows in enumerate(self.data):
                self.matrix[i, : len(rows)] = [p for p, _ in rows]
        # Compare peer fractions on a common integer grid, preserving exact ties.
        delta = self.matrix - x
        market = (np.rint(delta[:, :, :4] * self.scale) ** 2).mean(
            axis=2
        ) / self.scale**2
        city = (delta[:, :, 4:] ** 2).mean(axis=2)
        scores = {}
        for arm, dist in (("B", market + city), ("P", city), ("R", market)):
            best = dist.argmin(axis=1)
            nearest = dist[np.arange(len(best)), best]
            order = np.lexsort((-np.arange(len(best)), nearest))
            for key in "BC" if arm == "B" else arm:
                idx = select(order, self.months, 1 if key == "C" else 6)
                if not idx:
                    scores[key] = None
                    continue
                pay = [self.data[i][best[i]][1] for i in idx]
                scores[key] = [
                    sum(g > 0 for g, _ in pay),
                    fsum(m for _, m in pay) / 5,
                    [self.keys[i][best[i]] for i in idx],
                ]
        return [fsum(self.rates) / len(self.rates), scores]


def decide(f, ev):
    out = {**f, "E": f["B"], **dict.fromkeys("BCPRYLT", f["H"])}
    if ev is None:
        return out
    for arm, q in ev[1].items():
        if q and q[0] >= 3:
            if arm == "B":
                out["Y"] = -f["A"] / 2
            if q[1] > 0:
                out[arm] = -f["A"] / 2
                if arm == "B":
                    out["T"] = f["A"] / 2
                    if q[0] >= 4:
                        out["L"] = out["B"]
    return out


def audit(rows):
    out = base.audit(rows)
    records = []
    blocks = defaultdict(list)
    full = defaultdict(list)
    bins = defaultdict(Counter)
    losses = defaultdict(list)
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            if "echo" not in c:
                continue
            n, last, ev = c["echo"]
            f = c["forecast_sign"]
            gain = -f["A"] * c["observed_sign"]
            full[t, f["A"]].append(f["H"] != c["observed_sign"])
            records.append([t, k, n, last, ev, gain])
            if ev is None:
                continue
            rate, scores = ev
            if scores["B"]:
                blocks[t, f["A"]].append((gain, f["B"] != f["H"]))
                bins[str(scores["B"][0])].update(n=1, reverse=int(gain > 0))
            if all(scores.values()):
                losses["history"].append((rate - (gain > 0)) ** 2)
                for key, v in scores.items():
                    losses[key].append((v[0] / 5 - (gain > 0)) ** 2)
    majority = [v for v in full.values() if 2 * sum(v) > len(v)]
    out["echo"] = {
        "records": records,
        "selection": prior.selection(blocks),
        "bins": dict(bins),
        "groups": len(full),
        "majority_groups": len(majority),
        "majority_errors": sum(map(sum, majority)),
        "errors": sum(map(sum, full.values())),
        "brier": {k: fsum(v) / len(v) for k, v in losses.items()},
        "common": len(losses["history"]),
        "stress": wave.stress(rows, "H"),
    }
    return out


class Study(prior.Study):
    ARMS = prior.Study.ARMS + "E"
    PAIRS = prior.Study.PAIRS + ("E-N",)
    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        (stage, seq, panels), extra = book
        if stage == "initial":
            for w in rows:
                for k, c in w["cities"].items():
                    w["cities"][k] = project(c, decide(c["forecast_pct"], None))
            return rows

        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        cal = extra[0][0][0]
        old = {w["origin"]: w["cities"] for w in self.cache[name]["initial"]}
        tape = {}
        for w in rows:
            t = w["origin"]
            tape[t] = features(old[t], w["cities"], clock[t], extra[0][0])
        if name == "market52":
            self.echo_source = (cal, ids, tape)
        if name == "market16":
            source, groups, history = self.echo_source
            pools = {"transfer": source_pool(groups, ids)}
        else:
            source, history = cal, tape
            pools = {
                g: {k for k, v in ids.items() if v in TRAIN and v != g}
                for g in set(ids.values())
            }
        dates = [w["origin"] for w in seq[stage]]
        if list(history) != dates or list(tape) != dates:
            raise ValueError("misaligned analogue history")
        fits = {
            g: Analogues(len(groups) if name == "market16" else len(ids), len(ids))
            for g in pools
        }
        cursor = 0
        for w, end in zip(rows, histories(seq[stage]), strict=True):
            t = w["origin"]
            while cursor < end:
                origin = dates[cursor]
                for group, fit in fits.items():
                    keys = sorted(pools[group].intersection(history[origin]))
                    batch = {k: history[origin][k] for k in keys}
                    fit.add(
                        origin,
                        keys,
                        outcomes(source, origin, batch, pools[group], clock[t]),
                    )
                cursor += 1
            for k, c in w["cities"].items():
                ev = None
                if k in tape[t]:
                    fit = fits["transfer" if name == "market16" else ids[k]]
                    ev = fit.score(tape[t][k][1])
                    c["echo"] = (
                        len(fit.months),
                        fit.keys[-1][0][0] if fit.keys else None,
                        ev,
                    )
                w["cities"][k] = project(c, decide(c["forecast_pct"], ev))
        return rows


def reconcile(result, parent, proxy):
    for stage, data in result.items():
        data["checks"]["source_risk"] = parent[stage]["checks"]["source_risk"]
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                if stage == "initial":
                    if any(
                        g["all"]["scores"][a] != g["all"]["scores"]["A"]
                        for a in "HBCRPYLT"
                    ):
                        raise ValueError("modified initial call")
                    continue
                for period in ("all", "recent"):
                    z = g[period]
                    q = z["audit"]["echo"]
                    counts = parent[stage][section][name][period]["audit"]["silent"][
                        "parts"
                    ]["++"]
                    if (
                        len(q["records"]) != counts["n"]
                        or q["errors"] != counts["errors"]
                        or q["selection"]["net"] != z["pairs"]["B-H"]["net"]
                        or q["stress"]["net"] != z["pairs"]["B-H"]["net"]
                        or z["pairs"]["T-H"]["net"] != 0
                    ):
                        raise ValueError("unreconciled analogue ledger")
                    diff = z["pairs"]["B-H"]
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    z = g["all"]
                    q = z["audit"]["echo"]
                    stress = q["stress"]
                    data["checks"][name + "_stable"] = (
                        q["common"] > 0
                        and q["brier"]["B"] < q["brier"]["history"]
                        and min(
                            stress["drop_city"],
                            stress["drop_origin"],
                            stress["drop_year"],
                            q["selection"]["excess"],
                            *(z["pairs"]["B-" + a]["net"] for a in "CPR"),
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
