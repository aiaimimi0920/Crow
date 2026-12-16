"""Audit stable calls against local reversals, training only on past disagreements."""

from collections import Counter, defaultdict
from datetime import date
from math import fsum, tanh

from . import city_resale_entryexit as base
from . import city_resale_switchwave as wave
from .city_direction import direction
from .city_fold_harness import TRAIN, project
from .city_pmi_once import prices
from .city_resale_crossfitprice import source_pool
from .city_resale_doubleguard import distinct
from .city_resale_identity import histories
from .city_resale_switchblocks import average
from .city_resale_switchvalue import Fit, outcomes
from .run_city_early_cross import cold


def classify(a0, a, v):
    s = direction(a)
    if not s or not a0:
        return "flat"
    if s * direction(a0) < 0:
        return "switch"
    return "".join("0+-"[s * direction(cold(q))] for q in (v[:3], v[1:]))


def features(old, new, info, cal):
    if old.keys() != new.keys() or len(old) < 2:
        raise ValueError("unmatched prior cities")
    sums = [
        sum(direction(c["forecast_pct"]["A"]) for c in batch.values())
        for batch in (old, new)
    ]
    m = date.fromisoformat(info["reference_month"] + "-01")
    tags = {}
    batch = {}
    for k, c in new.items():
        prev, now = old[k]["forecast_pct"], c["forecast_pct"]
        a0, a = prev["A"], now["A"]
        s = direction(a)
        v = prices(cal, m, k, 4, info["issued_on"])
        if v[-1] != c["ticks"][0]:
            raise ValueError("unmatched resale price")
        tags[k] = classify(a0, a, v)
        if tags[k] != "+-":
            continue
        if a != now["B"]:
            raise ValueError("parent already withdrew a stable call")
        x = (
            1,
            s,
            tanh(abs(a0)),
            tanh(abs(a)),
            *(s * tanh((z - 1000) / 5) for z in v[-2:]),
            s * direction(prev["N"]),
            s * direction(now["N"]),
            s * direction(c["ticks"][1] - 1000),
            *((s * total - 1) / (len(new) - 1) for total in sums),
        )
        batch[k] = (a, x)
    return tags, batch


def decide(f, ev):
    out = {**f, **dict.fromkeys("HBCPRYLT", f["B"])}
    if ev is None:
        return out
    _, _, scores, weak = ev
    flags = {"C": True, "L": weak}
    if scores:
        avg = average(scores)
        flags.update(
            B=min(avg) > 0,
            P=min(scores["B"]) > 0,
            R=min(scores["L"]) > 0,
            Y=avg[0] > 0,
            T=weak and min(avg) > 0,
        )
    out.update({arm: -f["A"] / 2 for arm, on in flags.items() if on})
    return out


def selection(blocks):
    eligible = actions = choices = net = 0
    expected = []
    for group in blocks.values():
        n = sum(on for _, on in group)
        eligible += len(group)
        actions += n
        choices += n if n < len(group) else 0
        net += sum(g for g, on in group if on)
        expected.append(n * sum(g for g, _ in group) / len(group))
    random = fsum(expected)
    return {
        "scored": eligible,
        "actions": actions,
        "choice_actions": choices,
        "net": net,
        "random": random,
        "excess": net - random,
    }


def breakdown(rows):
    parts = {a + b: Counter(n=0, errors=0) for a in "+0-" for b in "+0-"}
    parts.update({a: Counter(n=0, errors=0) for a in ("flat", "switch", "early")})
    blocks = defaultdict(list)
    records = []
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            y = c["observed_sign"]
            tag, ev = c.get("silent", ("early", None))
            parts[tag].update(n=1, errors=int(f["H"] != y))
            if ev is not None:
                gain = -f["A"] * y
                records.append([t, k, *ev, gain])
                if ev[2] is not None:
                    blocks[t, f["A"]].append((gain, f["B"] != f["H"]))
    total = sum(v["errors"] for v in parts.values())
    for v in parts.values():
        v["rate"] = v["errors"] / v["n"] if v["n"] else None
        v["share"] = v["errors"] / total if total else None
    return {
        "parts": parts,
        "records": records,
        "selection": selection(blocks),
        "stress": wave.stress(rows, "H"),
    }


class Study(wave.Study):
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
        tags = {}
        for w in rows:
            t = w["origin"]
            tags[t], tape[t] = features(old[t], w["cities"], clock[t], cal)
        if name == "market52":
            self.silent_source = (cal, ids, tape)
        if name == "market16":
            source, groups, history = self.silent_source
            pools = {"transfer": source_pool(groups, ids)}
        else:
            source, history = cal, tape
            pools = {
                g: {k for k, v in ids.items() if v in TRAIN and v != g}
                for g in set(ids.values())
            }
        dates = [w["origin"] for w in seq[stage]]
        if list(history) != dates or list(tape) != dates:
            raise ValueError("misaligned silent history")
        fits = {g: Fit() for g in pools}
        cursor = 0
        for w, end in zip(rows, histories(seq[stage]), strict=True):
            t = w["origin"]
            while cursor < end:
                prior = dates[cursor]
                for group, fit in fits.items():
                    fit.add(
                        prior,
                        outcomes(source, prior, history[prior], pools[group], clock[t]),
                    )
                cursor += 1
            for k, c in w["cities"].items():
                ev = None
                if k in tape[t]:
                    fit = fits["transfer" if name == "market16" else ids[k]]
                    a, x = tape[t][k]
                    weak = abs(a) < abs(old[t][k]["forecast_pct"]["A"]) and x[8] < 0
                    ev = (
                        len(fit.months),
                        fit.months[-1] if fit.months else None,
                        fit.estimate(x),
                        weak,
                    )
                f = decide(c["forecast_pct"], ev)
                w["cities"][k] = {**project(c, f), "silent": (tags[t][k], ev)}
        return rows

    @staticmethod
    def audit(rows):
        out = base.audit(rows)
        if "silent" in next(iter(rows[-1]["cities"].values())):
            out["silent"] = breakdown(rows)
        return out


def check(z):
    p = z["pairs"]
    q = z["audit"]["silent"]
    parts = q["parts"]
    n = p["B-H"]["n"]
    if (
        sum(v["n"] for v in parts.values()) != n
        or sum(v["errors"] for v in parts.values()) != n - z["scores"]["H"]["hits"]
        or parts["+-"]["n"] != len(q["records"])
        or sum(r[-1] for r in q["records"]) != p["C-H"]["net"]
        or q["stress"]["net"] != p["B-H"]["net"]
        or q["selection"]["net"] != p["B-H"]["net"]
        or z["scores"]["H"]["directional_n"] != z["scores"]["B"]["directional_n"]
    ):
        raise ValueError("unreconciled silent ledger")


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
                    check(z)
                    diff = z["pairs"]["B-H"]
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    z = g["all"]
                    q = z["audit"]["silent"]
                    stress = q["stress"]
                    data["checks"][name + "_stable"] = (
                        min(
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
