"""Separate mechanical three-month expiry from evidence in the incoming print."""

from collections import defaultdict
from datetime import date
from math import prod

from . import city_resale_doubleguard as guard
from . import city_resale_flowkernel as flow
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired


def classify(ticks, side):
    def margin(values, shift=0):
        return side * (prod(2 * x + shift * side for x in values) - 2000 ** len(values))

    old, new, drop = ticks[:3], ticks[1:], ticks[1:3]
    if margin(old) >= 0 or margin(new) <= 0:
        return "other", False
    if margin(ticks) > 0:
        return ("both" if margin(drop) > 0 else "entry"), False
    if margin(drop) <= 0:
        return "neither", False
    stable = (
        margin(old, 1) < 0
        and margin(new, -1) > 0
        and margin(drop, -1) > 0
        and margin(ticks, 1) <= 0
    )
    return "exit", stable


def intervene(f, old, cal, info, k, ticks):
    a = f["A"]
    s = direction(a)
    out = dict.fromkeys(guard.ARMS, f["B"])
    out.update(N=f["N"], D=f["D"], A=a, R=f["R"])
    if old is None or s * direction(old) != -1:
        return out, None
    if out["H"] != a:
        raise ValueError("guard already reversed a switch")
    month = date.fromisoformat(info["reference_month"] + "-01")
    tape = prices(cal, month, k, 4, info["issued_on"])
    if tape[-1] != ticks[0]:
        raise ValueError("different revision price")
    tag, robust = classify(tape, s)
    backed = s * (ticks[1] - 1000) > 0
    act = tag == "exit" and not backed
    flags = {
        "B": act,
        "C": True,
        "Y": tag == "exit",
        "P": act and out["R"] != a,
        "T": not backed and s * (ticks[0] - 1000) <= 0,
        "L": act and robust,
    }
    out.update({arm: -a / 2 for arm, on in flags.items() if on})
    return out, tag + ("_backed" if backed else "_unbacked")


def audit(rows):
    out = flow.audit(rows)
    groups = defaultdict(list)
    records = []
    for w in rows:
        for k, c in w["cities"].items():
            if "issued" not in c:
                continue
            f = c["forecast_pct"]
            a = f["A"]
            y = c["observed_pct"]
            tag = c["switch"]
            arms = "".join(j for j in "BRHPYCLT" if f[j] != a)
            records.append(
                [
                    c["issued"],
                    k,
                    c["year_end"],
                    w["origin"],
                    arms,
                    -direction(a) * c["observed_sign"],
                    abs(-a / 2 - y) - abs(a - y),
                    tag,
                ]
            )
            if tag:
                groups[tag].append(c)
                if "R" in arms:
                    groups["risk_" + tag].append(c)
    out["switches"] = {
        "records": records,
        "parts": {tag: paired(cs, "C", "H") for tag, cs in groups.items()},
    }
    return out


class Study(guard.Study):
    audit = staticmethod(audit)
    PAIRS = guard.PAIRS + tuple(a + "-H" for a in "CYPLT")

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        (stage, _, panels), extra = book
        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        old = {}
        if stage == "revision":
            old = {w["origin"]: w["cities"] for w in self.cache[name]["initial"]}
        cal = extra[0][0][0]
        for w in rows:
            t = w["origin"]
            for k, c in w["cities"].items():
                prev = old[t][k]["forecast_pct"]["A"] if old else None
                f, tag = intervene(
                    c["forecast_pct"], prev, cal, clock[t], k, c["ticks"]
                )
                w["cities"][k] = {**project(c, f), "switch": tag}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        return flow.extra_checks(stats, transfer, checks)


def reconcile(result, parent, proxy):
    for stage, data in result.items():
        data["checks"]["source_risk"] = parent[stage]["checks"]["source_risk"]
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                if stage == "initial":
                    if any(
                        r[4].count("H") != r[4].count(a)
                        for r in g["all"]["audit"]["switches"]["records"]
                        for a in "BCYPTL"
                    ):
                        raise ValueError("modified initial guard")
                    continue
                for period in ("all", "recent"):
                    z = g[period]
                    diff = z["pairs"]["B-H"]
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                    parts = z["audit"]["switches"]["parts"]
                    for arm, prefix in (("C", ""), ("P", "risk_exit_unbacked")):
                        keys = [
                            k
                            for k in parts
                            if (k == prefix if prefix else not k.startswith("risk_"))
                        ]
                        for key in ("gained", "lost"):
                            if (
                                sum(parts[k][key] for k in keys)
                                != z["pairs"][arm + "-H"][key]
                            ):
                                raise ValueError("unaccounted switch")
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
                g["unique"] = {a: guard.distinct(rows, a, False) for a in "BRHPYCLT"}
                if name != "market52":
                    u = g["unique"]["B"]
                    data["checks"][name + "_unique"] = (
                        min(u["drop_city"], u["drop_month"]) > 0
                        and u["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    p = g["all"]["pairs"]
                    data["checks"][name + "_evidence"] = (
                        min(p["B-Y"]["net"], p["L-H"]["net"]) > 0
                    )
