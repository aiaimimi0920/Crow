"""Compare the long forecast to a rolling fit on the last 36 active origins."""

from collections import Counter, defaultdict, deque

from . import city_resale_entryexit as base
from . import city_resale_switchpool as pool
from .city_fold_harness import TRAIN, project
from .city_resale_crossfitprice import source_pool
from .city_resale_doubleguard import distinct
from .city_resale_identity import histories
from .city_resale_switchblocks import average
from .city_resale_switchvalue import Fit


class Recent:
    def __init__(self):
        self.rows = deque(maxlen=36)
        self.model = None

    def add(self, t, rows):
        if rows:
            self.rows.append((t, rows))
            self.model = None

    def forecast(self, x):
        if self.model is None:
            self.model = Fit()
            for t, rows in self.rows:
                self.model.add(t, rows)
        scores = self.model.estimate(x)
        if scores is None:
            raise ValueError("insufficient active months")
        return [self.rows[0][0], self.rows[-1][0], average(scores)]


def choose(c, hist, x):
    if not c["block"][3]:
        return ["cold", None, None, None, None]
    own = c["pool"][2]
    values = c["value"][2] if own else c["block"][2]
    start, end, short = hist[own].forecast(x)
    return ["native" if own else "shared", start, end, average(values), short]


def decide(f, record):
    a = f["A"]
    out = {**f, **dict.fromkeys("BRPLT", a), "C": f["B"]}
    if not record or record[0] == "cold":
        return out
    own = record[0] == "native"
    r, p = [min(scores) > 0 for scores in record[3:]]
    if r != (f["Y" if own else "B"] != a) or f["H"] != a:
        raise ValueError("unmatched long decision")
    b = r and p
    rules = {"B": b, "R": r, "P": p, "L": b and own, "T": b and not own}
    out.update({k: -a / 2 for k, on in rules.items() if on})
    return out


class Study(pool.Study):
    PAIRS = pool.Study.PAIRS + tuple(a + "-A" for a in "RPLT")

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        (stage, seq, panels), extra = book
        if stage == "initial":
            for w in rows:
                for k, c in w["cities"].items():
                    w["cities"][k] = project(c, decide(c["forecast_pct"], None))
            return rows
        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        source, groups, tapes = self.pooled
        if name == "market16":
            folds = {"transfer": source_pool(groups, ids)}
            tape = pool.series(self.cache, name, clock, extra[0][0][0])
        else:
            folds = {
                g: {k for k, v in ids.items() if v in TRAIN and v != g}
                for g in set(ids.values())
            }
            tape = tapes[name]
        own = "joint" if name == "joint" else "market52"
        other = "joint" if own == "market52" else "market52"
        history = {g: {True: Recent(), False: Recent()} for g in folds}
        schedule = seq[stage]
        cursor = 0
        for w, end in zip(rows, histories(schedule), strict=True):
            t = w["origin"]
            while cursor < end:
                u = schedule[cursor]["origin"]
                for g, keys in folds.items():
                    a, b = [
                        pool.settle(source, u, tapes[key][u], keys, clock[t])
                        for key in (own, other)
                    ]
                    history[g][True].add(u, list(a.values()))
                    history[g][False].add(u, pool.mix(a, b)[0])
                cursor += 1
            for k, c in w["cities"].items():
                hist = history["transfer" if name == "market16" else ids[k]]
                record = choose(c, hist, tape[t][k][1]) if k in tape[t] else None
                f = decide(c["forecast_pct"], record)
                w["cities"][k] = {**project(c, f), "horizon": record}
        return rows

    @staticmethod
    def audit(rows):
        out = base.audit(rows)
        parts = defaultdict(Counter)
        ledger = []
        cities, months = Counter(), Counter()
        for w in rows:
            t = w["origin"]
            for k, c in w["cities"].items():
                e = c.get("horizon")
                if not e:
                    continue
                tag = e[0]
                f = c["forecast_sign"]
                gain = -c["observed_sign"] * f["A"]
                if tag != "cold":
                    tag += (
                        "_"
                        + {
                            (True, True): "both",
                            (True, False): "long",
                            (False, True): "short",
                            (False, False): "neither",
                        }[f["R"] != f["A"], f["P"] != f["A"]]
                    )
                if f["B"] != f["A"]:
                    cities[k] += gain
                    months[t] += gain
                parts[tag].update(n=1, net=gain)
                ledger.append([t, k, *e, gain])
        net = sum(cities.values())
        ts = [months[w["origin"]] for w in rows]
        out["horizon"] = {
            "parts": dict(parts),
            "records": ledger,
            "outside": net - months["2023-03-12"],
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
                        g["all"]["scores"][a] != g["all"]["scores"]["A"]
                        for a in "BRPLT"
                    ):
                        raise ValueError("changed initial baseline")
                    continue
                for period in ("all", "recent"):
                    z = g[period]
                    diff = z["pairs"]["B-A"]
                    if any(
                        z["pairs"]["L-A"][field] + z["pairs"]["T-A"][field]
                        != diff[field]
                        for field in ("lost", "gained")
                    ):
                        raise ValueError("nonexclusive histories")
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                z = g["all"]
                v = z["audit"]["horizon"]
                if name in ("joint", "market16"):
                    data["checks"][name + "_stable"] = (
                        min(
                            v["drop_city"],
                            v["drop_origin"],
                            v["drop_year"],
                            *(z["pairs"]["B-" + a]["net"] for a in "RP"),
                        )
                        > 0
                    )
                if name == "primary":
                    data["checks"]["primary_drop_city"] = v["drop_city"] > 0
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
