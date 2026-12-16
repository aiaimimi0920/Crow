"""Route the history length using only other cities' contemporaneous switches."""

from collections import Counter, defaultdict, deque
from math import isclose
from statistics import mean

from . import city_resale_entryexit as base
from . import city_resale_switchhorizon as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_doubleguard import distinct


def switches(old, now):
    if old.keys() != now.keys() or len(now) < 2:
        raise ValueError("unmatched wave cities")
    out = {}
    for k, v in now.items():
        s = direction(v)
        out[k] = s if s * direction(old[k]) == -1 else 0
    return out


def breadth(k, today, history):
    s = today[k]
    if not s:
        raise ValueError("not a switch")

    def count(month):
        if month.keys() != today.keys():
            raise ValueError("different historical peers")
        return sum(v == s for j, v in month.items() if j != k)

    return [
        count(today),
        max(map(count, history)) if len(history) == 12 else None,
        len(today) - 1,
    ]


def decide(f, counts):
    out = {**f, "C": f["B"], "Y": f["A"]}
    if counts is None:
        out.update(dict.fromkeys("BYLT", f["A"]))
        return out
    n, peak, total = counts
    record = peak is not None and n > peak
    tests = {
        "B": record,
        "Y": not record,
        "L": 4 * n >= total,
        "T": peak is not None and n >= peak + 2,
    }
    out.update({k: f["P" if use_short else "R"] for k, use_short in tests.items()})
    return out


def stress(rows, key):
    monthly = []
    cities = Counter()
    for w in rows:
        gain = n = 0
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f["B"] != f[key]:
                v = f["B"] * c["observed_sign"]
                cities[k] += v
                gain += v
                n += 1
        monthly.append((w["origin"], gain, n))
    net = sum(cities.values())
    rates = [g / n for _, g, n in monthly if n]
    values = [g for _, g, _ in monthly]
    return {
        "net": net,
        "months": len(rates),
        "equal_month": mean(rates) if rates else None,
        "drop_city": net - max([0, *cities.values()]),
        "drop_origin": net - max([0, *values]),
        "drop_year": net
        - max([0] + [sum(values[i : i + 12]) for i in range(len(values) - 11)]),
        "outside": sum(g for t, g, _ in monthly if t[:7] not in ("2023-03", "2023-04")),
    }


class Study(prior.Study):
    PAIRS = prior.Study.PAIRS + ("Y-A",)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        stage, _, panels = book[0]
        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        history = deque(maxlen=12)

        def values(w):
            return {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}

        old = {w["origin"]: values(w) for w in self.cache[name]["initial"]}
        last = None
        for w in rows:
            t = w["origin"]
            if last is not None and clock[t]["issued_on"] <= last:
                raise ValueError("noncausal wave clock")
            last = clock[t]["issued_on"]
            today = switches(old[t], values(w)) if stage == "revision" else None
            for k, c in w["cities"].items():
                ev = c.get("horizon")
                counts = breadth(k, today, history) if ev and ev[0] != "cold" else None
                f = decide(c["forecast_pct"], counts)
                w["cities"][k] = {**project(c, f), "wave": counts}
            if today is not None:
                history.append(today)
        return rows

    @staticmethod
    def audit(rows):
        out = base.audit(rows)
        parts = defaultdict(Counter)
        ledger = []
        for w in rows:
            for k, c in w["cities"].items():
                if c.get("wave") is None:
                    continue
                n, peak, total = c["wave"]
                f = c["forecast_sign"]
                choice = "record" if peak is not None and n > peak else "ordinary"
                long = f["R"] != f["A"]
                short = f["P"] != f["A"]
                tag = (
                    "both"
                    if short and long
                    else "long"
                    if long
                    else "short"
                    if short
                    else "none"
                )
                gain = -f["A"] * c["observed_sign"]
                parts[choice + "_" + tag].update(n=1, net=gain)
                ledger.append([w["origin"], k, n, peak, total, tag, gain])
        out["wave"] = {
            "parts": dict(parts),
            "records": ledger,
            "stress": {a: stress(rows, a) for a in "ARP"},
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
                        for a in "BRPLYT"
                    ):
                        raise ValueError("changed initial predictions")
                    continue
                for period in ("all", "recent"):
                    z = g[period]
                    p = z["pairs"]
                    diff = p["B-A"]
                    for key in ("gained", "lost", "net", "mae_delta_pp"):
                        if not isclose(
                            p["B-A"][key] + p["Y-A"][key],
                            p["R-A"][key] + p["P-A"][key],
                            abs_tol=1e-12,
                        ):
                            raise ValueError("unmatched routing payoffs")
                    for k, v in z["audit"]["wave"]["stress"].items():
                        if p["B-" + k]["net"] != v["net"]:
                            raise ValueError("unmatched wave stress")
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                z = g["all"]
                v = z["audit"]["wave"]["stress"]["A"]
                if name in ("joint", "market16"):
                    data["checks"][name + "_stable"] = (
                        v["months"] > 0
                        and min(
                            v["drop_city"],
                            v["drop_origin"],
                            v["drop_year"],
                            v["outside"],
                            v["equal_month"],
                            *(z["pairs"]["B-" + a]["net"] for a in "RPC"),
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
