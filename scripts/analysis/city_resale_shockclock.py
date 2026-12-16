"""Audit changes of target and control group at fixed published prices."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_shockbreadth as prior


def select(cells):
    groups = defaultdict(list)
    records = {}
    for k, c in cells.items():
        s, r, _ = prior.snapshot(c)
        if s and not r:
            groups[s].append(k)
        if s and s == r:
            records[k] = s
    pairs = {}
    for k, s in records.items():
        price = cells[k]["forecast_pct"]["D"]
        distances = {
            u: round(abs(cells[u]["forecast_pct"]["D"] - price), 9) for u in groups[s]
        }
        if distances:
            best = min(distances.values())
            pairs[k] = (s, tuple(sorted(u for u, v in distances.items() if v == best)))
    return pairs


def excess(k, pair, labels):
    s, controls = pair
    return int(labels[k] == s) - Fraction(
        sum(labels[u] == s for u in controls), len(controls)
    )


def describe(values):
    monthly = defaultdict(list)
    annual = defaultdict(Fraction)
    for t, v in values:
        monthly[t].append(v)
        annual[t[:4]] += v
    return {
        "n": len(values),
        "net": str(sum(annual.values())),
        "monthly": float(mean(map(mean, monthly.values()))) if monthly else None,
        "without_two": str(sum(sorted(annual.values())[:-2])),
    }


def decompose(early, late):
    changes = defaultdict(list)
    matrix = {k: Fraction() for k in ("EE", "EL", "LE", "LL")}
    same = changed = own = 0
    for m in sorted(early.keys() | late.keys()):
        if m not in early or m not in late:
            stage, entry = ("E", early[m]) if m in early else ("L", late[m])
            t, pairs, labels = entry
            for k, pair in pairs.items():
                changes[stage + "_boundary"].append((t, excess(k, pair, labels)))
            continue
        a, e, y = early[m]
        b, l, z = late[m]
        if (
            add_months(date.fromisoformat(a), 1) != date.fromisoformat(b)
            or y.keys() != z.keys()
        ):
            raise ValueError("unmatched release clocks")
        for k, pair in e.items():
            group = "up" if pair[0] > 0 else "down"
            for tag, t, target in (("E", a, y), ("L", b, z)):
                v = excess(k, pair, target)
                changes["fixed_" + tag].append((t, v))
                changes["fixed_" + tag + "_" + group].append((t, v))
        for k in e.keys() | l.keys():
            if k not in l:
                changes["E_only"].append((a, excess(k, e[k], y)))
            elif k not in e:
                changes["L_only"].append((b, excess(k, l[k], z)))
            else:
                if e[k][0] != l[k][0]:
                    raise ValueError("record direction drift")
                side = e[k][0]
                same += int(e[k] == l[k])
                changed += int(e[k] != l[k])
                own += int(z[k] == side) - int(y[k] == side)
                for i, pair in (("E", e[k]), ("L", l[k])):
                    for j, target in (("E", y), ("L", z)):
                        matrix[i + j] += excess(k, pair, target)
    target = (matrix["EL"] - matrix["EE"] + matrix["LL"] - matrix["LE"]) / 2
    controls = matrix["LL"] - matrix["EE"] - target
    return {
        "matched": same + changed,
        "same": same,
        "changed": changed,
        "own": own,
        "matrix": {k: str(v) for k, v in matrix.items()},
        "target": str(target),
        "controls": str(controls),
        "groups": {k: describe(v) for k, v in sorted(changes.items())},
    }


class Study:
    ARMS = prior.ARMS
    PAIRS = prior.PAIRS
    audit = staticmethod(prior.audit)
    extra_checks = staticmethod(prior.extra_checks)

    def __init__(self):
        self.tapes = defaultdict(dict)

    def replay(self, windows, clock, book, ids, train):
        rows = prior.replay(windows, clock, book, ids, train)
        stage, _, panels = book[0]
        family = (
            "joint" if windows is not panels["current"] else "market" + str(len(ids))
        )
        tape = {}
        for w in rows:
            t = w["origin"]
            m = clock[t]["reference_month"]
            cs = w["cities"]
            if m in tape:
                raise ValueError("duplicate price month")
            tape[m] = (t, select(cs), {k: c["observed_sign"] for k, c in cs.items()})
        self.tapes[family][stage] = tape
        return rows

    def audit_clocks(self, results):
        out = {}
        for family in ("joint", "market52", "market16"):
            tape = self.tapes[family]
            report = decompose(tape["revision"], tape["initial"])
            for stage, key in (("revision", "E"), ("initial", "L")):
                g = results[stage]["results" if family == "joint" else "transfer"][
                    family
                ]
                expected = g["all"]["audit"]["matched"]["nearest_both"]
                total = Fraction(report["matrix"][2 * key])
                n = report["matched"]
                for tag in ("_only", "_boundary"):
                    part = report["groups"].get(key + tag)
                    if part:
                        total += Fraction(part["net"])
                        n += part["n"]
                if n != expected["n"] or abs(float(total) - expected["net"]) > 1e-9:
                    raise ValueError("unreconciled peer result")
            out[family] = report
        return out
