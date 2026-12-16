"""Prevent an immediate second reversal of a just-revised city call."""

from collections import Counter, defaultdict
from math import fsum

from . import city_resale_flowkernel as flow
from . import city_resale_pricequantile as base
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_fundlag import ARMS, PAIRS
from .city_resale_handoff import clocks
from .city_reversal_metrics import paired


def index(records, schedule):
    times = {w["origin"]: (w["reference_month"], w["issued_on"]) for w in schedule}
    out = {}
    for t, k, m, issued, _, scores, *_ in records:
        if times[t] != (m, issued) or (t, k) in out:
            raise ValueError("unmatched risk issuance")
        out[t, k] = scores
    return out


def decide(f, ticks, old, p, previous, initial):
    a = f["A"]
    out = dict.fromkeys(ARMS, a)
    out.update(N=f["N"], D=f["D"])
    if p is None:
        return out, None
    if not direction(a):
        raise ValueError("scored a flat prediction")
    raw = p["B"] > 0.5
    same = direction(a) * direction(old) == 1
    confirmed = not initial or (
        previous is not None and previous["H"] + (p["B"] - p["H"]) > 0.5
    )
    act = raw and same and confirmed
    rules = {
        "R": raw,
        "C": p["C"] > 0.5,
        "P": p["P"] > 0.5,
        "H": raw and same,
        "B": act,
        "L": act and p["P"] > 0.5,
        "T": act and a * (ticks[1] - 1000) < 0,
        "Y": raw and same and previous is not None and previous["B"] > 0.5,
    }
    out.update({arm: -a / 2 for arm, on in rules.items() if on})
    reason = "changed" if not same else "common" if not confirmed else "kept"
    return out, reason if raw else "below"


def audit(rows):
    out = flow.audit(rows)
    ledger = []
    parts = defaultdict(list)
    for w in rows:
        for k, c in w["cities"].items():
            tag = c.get("guard")
            if tag is None:
                continue
            gain = -c["forecast_sign"]["A"] * c["observed_sign"]
            f = c["forecast_pct"]
            y = c["observed_pct"]
            delta = abs(-f["A"] / 2 - y) - abs(f["A"] - y)
            arms = "".join(a for a in "BRHPYCLT" if f[a] != f["A"])
            ledger.append(
                [c["issued"], k, c["year_end"], w["origin"], arms, gain, delta, tag]
            )
            if tag != "below":
                parts[tag].append(c)
    out["guard"] = {
        "records": ledger,
        "groups": {k: paired(v, "R", "A") for k, v in parts.items()},
    }
    return out


class Study:
    ARMS = ARMS
    PAIRS = PAIRS
    audit = staticmethod(audit)
    decide = staticmethod(decide)

    def __init__(self, parent):
        self.parent = parent
        self.cache = {}

    def replay(self, windows, clock, book, ids, train):
        (stage, seq, panels), extra = book
        initial = stage == "initial"
        other = "revision" if initial else "initial"
        simple = windows is panels["current"]
        name = "market" + str(len(ids)) if simple else "joint"
        scope = "transfer" if simple else "results"
        mapping = clocks(seq, stage)
        if name not in self.cache:
            reverse = panels["simple" if simple else "joint"]
            alt = (other, seq, {"joint": windows, "current": None})
            other_clock = {w["origin"]: w for w in seq[other]}
            self.cache[name] = {
                stage: base.replay(windows, clock, book, ids, train),
                other: base.replay(reverse, other_clock, (alt, extra), ids, train),
            }
        stored = self.cache[name]
        old = {w["origin"]: w["cities"] for w in stored[other]}

        def risks(version):
            audit = self.parent[version][scope][name]["all"]["audit"]
            return index(audit["odds"]["records"], seq[version])

        now, prior = risks(stage), risks(other)
        result = []
        for w in stored[stage]:
            t = w["origin"]
            earlier = mapping.get(t)
            cells = {}
            for k, c in w["cities"].items():
                prev = old[earlier][k]["forecast_pct"]["A"] if earlier else 0
                f, tag = self.decide(
                    c["forecast_pct"],
                    c["ticks"],
                    prev,
                    now.get((t, k)),
                    prior.get((earlier, k)),
                    initial,
                )
                cells[k] = {
                    **project(c, f),
                    "guard": tag,
                    "issued": clock[t]["issued_on"],
                }
            result.append({"origin": t, "cities": cells})
        return result

    @staticmethod
    def extra_checks(stats, transfer, checks):
        flow.extra_checks(stats, transfer, checks)
        for name, g in (stats | transfer).items():
            for period in ("all", "recent"):
                z = g[period]
                if (
                    sum(d["net"] for d in z["audit"]["guard"]["groups"].values())
                    != z["pairs"]["R-N"]["net"] - z["pairs"]["A-N"]["net"]
                ):
                    raise ValueError("unaccounted raw action")
                diff = z["pairs"]["B-R"]
                checks[name + "_" + period + "_guard"] = (
                    diff["net"] >= int(name in ("joint", "market16"))
                    and diff["mae_delta_pp"] <= 0
                )
        return {}


def distinct(rows, arm, action_only):
    first = {}
    for r in sorted(rows, key=lambda a: a[0]):
        if action_only and arm not in r[4]:
            continue
        key = (r[1], r[2])
        if key in first and first[key][0] == r[0]:
            raise ValueError("ambiguous first call")
        first.setdefault(key, r)
    cities, months = Counter(), Counter()
    values = []
    for _, k, m, _, arms, gain, delta, _ in first.values():
        if arm in arms:
            cities[k] += gain
            months[m] += gain
            values.append(delta)
    net = sum(cities.values())
    return {
        "n": len(first),
        "actions": len(values),
        "net": net,
        "mae_delta_pp": fsum(values) / len(first) if first else None,
        "drop_city": net - max([0, *cities.values()]),
        "drop_month": net - max([0, *months.values()]),
    }


def reconcile(results, parent):
    for stage, data in results.items():
        previous = parent[stage]["checks"]
        data["checks"]["source_risk"] = all(
            ok
            for k, ok in previous.items()
            if "risk" in k or "resolution" in k or "ranks" in k
        )
        data["source_checks"] = previous
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                pair = g["all"]["pairs"]["B-H"]
                if stage == "revision":
                    if pair["gained"] or pair["lost"] or pair["mae_delta_pp"] != 0:
                        raise ValueError("unexpected revised common test")
                elif name in ("joint", "market16"):
                    data["checks"][name + "_same_price"] = pair["net"] > 0
                if stage != "revision":
                    continue
                prev = results["initial"][section][name]
                rows = [
                    r for z in (prev, g) for r in z["all"]["audit"]["guard"]["records"]
                ]
                g["unique"] = {
                    tag: {a: distinct(rows, a, flag) for a in "BRHPYCLT"}
                    for tag, flag in (("issued", False), ("action", True))
                }
                if name != "market52":
                    s = g["unique"]["issued"]["B"]
                    data["checks"][name + "_unique"] = (
                        min(s["drop_city"], s["drop_month"]) > 0
                        and s["mae_delta_pp"] <= 0
                    )
