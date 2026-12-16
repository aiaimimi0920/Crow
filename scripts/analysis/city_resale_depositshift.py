"""Assess new turns against dated deposit and credit flows without modifying H."""

from collections import Counter
from datetime import date, timedelta
from math import fsum

from src.analysis.six_month.contracts import add_months

from . import city_resale_entryexit as base
from . import city_resale_switchwave as wave
from . import city_resale_twomarketveto as prior
from .city_credit import signal
from .city_direction import direction
from .city_fold_harness import project


def warning(panels, issued):
    cutoff = date.fromisoformat(issued) - timedelta(days=1)
    home, firm, credit = [signal(calendar, cutoff) for calendar in panels]
    if (
        home["month"] != firm["month"]
        or home["month"] != credit["month"]
        or home.get("coefficients") != firm.get("coefficients")
    ):
        raise ValueError("unmatched deposit evidence")
    h, y, p = -home["sign"], firm["sign"], credit["sign"]
    c = h if h == y else 0
    return {
        "month": home["month"],
        "signals": [home, firm, credit],
        "votes": {"B": c if c == p else 0, "C": c, "P": p, "R": h, "Y": y},
    }


def decide(f, old, votes):
    out = {**f, "E": f["B"], **dict.fromkeys("BCPRYLT", f["H"])}
    a = f["A"]
    s = direction(a)
    if old is None or not s or f["H"] != a:
        return out
    if votes["B"] == -s:
        out["L"] = -a / 2
    if direction(old) * s == -1:
        for key, v in votes.items():
            if v == -s:
                out[key] = -a / 2
        if votes["B"] == -s:
            out["T"] = a / 2
    return out


class Study(prior.Study):
    def __init__(self, parent, flows):
        super().__init__(parent)
        self.flows = flows

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        last = None
        previous = {}
        for w in rows:
            t = w["origin"]
            current = date.fromisoformat(t)
            if last and add_months(last, 1) != current:
                raise ValueError("nonconsecutive forecast origins")
            day = clock[t]["issued_on"]
            evidence = warning(self.flows[0], day)
            if warning(self.flows[1], day)["month"] is not None:
                raise ValueError("unexpected retrieval-time release")
            for k, c in w["cities"].items():
                f = decide(c["forecast_pct"], previous.get(k), evidence["votes"])
                w["cities"][k] = {**project(c, f), "shift": evidence}
                previous[k] = f["A"]
            last = current
        return rows

    @staticmethod
    def audit(rows):
        out = base.audit(rows)
        ledger = {}
        records = []
        reports = Counter()
        for w in rows:
            t = w["origin"]
            cs = w["cities"]
            head = next(iter(cs.values()))
            if "shift" not in head:
                continue
            info = head["shift"]
            vote = info["votes"]["B"]
            truth = direction(sum(c["observed_sign"] for c in cs.values()))
            net = n = 0
            for k, c in cs.items():
                f = c["forecast_pct"]
                on = f["B"] != f["H"]
                y = c["observed_pct"]
                gain = int(on) * vote * c["observed_sign"]
                delta = abs(f["B"] - y) - abs(f["H"] - y)
                records.append(
                    [c["issued"], k, c["year_end"], info["month"], t, on, gain, delta]
                )
                if on:
                    reports[info["month"]] += gain
                    net += gain
                    n += 1
            ledger[t] = {**info, "truth": truth, "actions": n, "net": net}
        counts = {}
        for k in "BCPRY":
            calls = [ev for ev in ledger.values() if ev["votes"][k]]
            counts[k] = {
                "n": len(calls),
                "hits": sum(ev["votes"][k] == ev["truth"] for ev in calls),
            }
        out["shift"] = {
            "records": records,
            "ledger": ledger,
            "counts": counts,
            "stress": wave.stress(rows, "H"),
            "reports": dict(reports),
            "drop_report": sum(reports.values()) - max([0, *reports.values()]),
        }
        return out


def first(rows, report):
    seen = {}
    for r in sorted(rows):
        if report and not r[5]:
            continue
        key = (r[1], r[3] if report else r[2])
        if key in seen and seen[key][0] == r[0]:
            raise ValueError("duplicate issuance")
        seen.setdefault(key, r)
    active = [r for r in seen.values() if r[5]]
    return {
        "n": len(seen),
        "actions": len(active),
        "net": sum(r[6] for r in active),
        "mae_delta_pp": fsum(r[7] for r in active) / len(seen) if seen else None,
    }


def reconcile(result, parent, proxy):
    for stage, data in result.items():
        data["checks"]["source_risk"] = parent[stage]["checks"]["source_risk"]
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                for period in ("all", "recent"):
                    z = g[period]
                    q = z["audit"]["shift"]
                    diff = z["pairs"]["B-H"]
                    if (
                        q["stress"]["net"] != diff["net"]
                        or sum(q["reports"].values()) != diff["net"]
                        or z["pairs"]["T-H"]["net"] != 0
                        or abs(
                            fsum(r[7] for r in q["records"]) / diff["n"]
                            - diff["mae_delta_pp"]
                        )
                        > 1e-10
                    ):
                        raise ValueError("incomplete shift ledger")
                    data["checks"][name + "_" + period + "_shift"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    z = g["all"]
                    q = z["audit"]["shift"]
                    stress = q["stress"]
                    data["checks"][name + "_stable"] = (
                        min(
                            stress["drop_city"],
                            stress["drop_origin"],
                            stress["drop_year"],
                            q["drop_report"],
                            *(z["pairs"]["B-" + a]["net"] for a in "CP"),
                        )
                        > 0
                    )
                if stage != "revision":
                    continue
                rows = [
                    r
                    for v in result.values()
                    for r in v[section][name]["all"]["audit"]["shift"]["records"]
                ]
                if name == "primary":
                    for seq in proxy[name].values():
                        for w in seq["windows"][:-156]:
                            rows.extend(
                                [
                                    w["issued_on"],
                                    k,
                                    w["reference_month"],
                                    None,
                                    w["origin"],
                                    False,
                                    0,
                                    0,
                                ]
                                for k in w["cities"]
                            )
                if len(rows) != 2 * g["all"]["pairs"]["B-H"]["n"]:
                    raise ValueError("missing shift dates")
                g["unique"] = {"report": first(rows, True), "price": first(rows, False)}
                if name in ("joint", "market16"):
                    data["checks"][name + "_unique"] = all(
                        q["net"] > 0 for q in g["unique"].values()
                    )
