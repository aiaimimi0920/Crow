"""Audit local price vetoes and pair their eligibility across forecasting systems."""

from collections import Counter, defaultdict
from datetime import date
from math import isclose

from . import city_resale_echoalarm as prior
from . import city_resale_entryexit as base
from . import city_resale_switchwave as wave
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_doubleguard import distinct
from .city_resale_silentturn import selection


def decide(f, signals):
    out = {**f, "E": f["B"], **dict.fromkeys("BCPRYLT", f["H"])}
    if signals is None:
        return out
    if f["A"] != f["H"] or not f["A"]:
        raise ValueError("unexpected veto candidate")
    past, now, first, last = signals
    active = {
        "B": all(signals),
        "C": True,
        "P": past and now,
        "R": first and last,
        "Y": now and last,
        "L": sum(signals) >= 3,
    }
    out.update({k: -f["A"] / 2 for k, on in active.items() if on})
    if active["B"]:
        out["T"] = f["A"] / 2
    return out


def votes(books, info, k, s):
    m = date.fromisoformat(info["reference_month"] + "-01")
    return [
        s * (q - 1000) < 0
        for cal in books
        for q in prices(cal, m, k, 2, info["issued_on"])
    ]


def tally(part, gain, on):
    part.update(n=1, net=gain, actions=int(on), action_net=gain * on)


def audit(rows):
    out = base.audit(rows)
    records = []
    blocks = defaultdict(list)
    parts = defaultdict(Counter)
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            if "veto" not in c:
                continue
            flags, n = c["veto"]
            f = c["forecast_sign"]
            s = f["A"]
            gain = -s * c["observed_sign"]
            on = f["B"] != f["H"]
            blocks[t, s].append((gain, on))
            records.append([t, k, s, flags, n, c["observed_pct"], gain])
            tally(parts["both_against" if n == [-1, -1] else "other"], gain, on)
            tally(parts["votes_" + str(sum(flags))], gain, on)
    out["veto"] = {
        "records": records,
        "parts": dict(parts),
        "selection": selection(blocks),
        "stress": wave.stress(rows, "H"),
    }
    return out


class Study(prior.Study):
    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        (stage, _, panels), extra = book
        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        old = {w["origin"]: w["cities"] for w in self.cache[name]["initial"]}
        for w in rows:
            t = w["origin"]
            for k, c in w["cities"].items():
                flags = None
                f = c["forecast_pct"]
                if stage == "revision" and c["silent"][0] == "--":
                    s = direction(f["A"])
                    flags = votes(extra[0][0], clock[t], k, s)
                    n = [direction(q["forecast_pct"]["N"]) * s for q in (old[t][k], c)]
                    c = {**c, "veto": (flags, n)}
                w["cities"][k] = project(c, decide(f, flags))
        return rows


def match(main, simple):
    def index(rows):
        out = {(t, k): r for t, k, *r in rows}
        if len(out) != len(rows):
            raise ValueError("repeated veto")
        return out

    x, y = index(main), index(simple)
    groups = defaultdict(Counter)
    for key in x.keys() | y.keys():
        if key in x and key in y:
            a, b = x[key], y[key]
            if (
                a[:2] != b[:2]
                or not isclose(a[3], b[3], abs_tol=1e-7)
                or a[-1] != b[-1]
            ):
                raise ValueError("different same-city veto")
            tag = "both"
        else:
            tag = "main" if key in x else "simple"
        _, flags, _, _, gain = x[key] if key in x else y[key]
        tally(groups[tag], gain, all(flags))
    return dict(groups)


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
                    q = z["audit"]["veto"]
                    if (
                        sum(r[-1] for r in q["records"]) != z["pairs"]["C-H"]["net"]
                        or len(q["records"]) != q["selection"]["scored"]
                        or q["selection"]["net"] != z["pairs"]["B-H"]["net"]
                        or q["stress"]["net"] != z["pairs"]["B-H"]["net"]
                        or z["pairs"]["T-H"]["net"] != 0
                    ):
                        raise ValueError("unreconciled veto ledger")
                    diff = z["pairs"]["B-H"]
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    z = g["all"]
                    q = z["audit"]["veto"]
                    stress = q["stress"]
                    data["checks"][name + "_stable"] = (
                        min(
                            stress["drop_city"],
                            stress["drop_origin"],
                            stress["drop_year"],
                            q["selection"]["excess"],
                            *(z["pairs"]["B-" + a]["net"] for a in "PRY"),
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

    data = result["revision"]
    matched = {}
    for period in ("all", "recent"):
        a, b = data["results"]["joint"][period], data["transfer"]["market52"][period]
        groups = match(a["audit"]["veto"]["records"], b["audit"]["veto"]["records"])
        matched[period] = groups
        for tag, z in (("main", a), ("simple", b)):
            for field, arm in (("net", "C"), ("action_net", "B")):
                if (
                    sum(v[field] for k, v in groups.items() if k in ("both", tag))
                    != z["pairs"][arm + "-H"]["net"]
                ):
                    raise ValueError("unaccounted veto payoff")
    data["veto_matched"] = matched
