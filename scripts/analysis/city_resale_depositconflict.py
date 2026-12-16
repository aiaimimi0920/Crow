"""When credit contradicts deposit rotation, compare it to two as-of majorities."""

from collections import Counter, defaultdict
from datetime import date

from . import city_resale_depositshift as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_billturn import trailing


def context(info, cs, cal, evidence):
    m = date.fromisoformat(info["reference_month"] + "-01")
    votes = evidence["votes"]
    p = votes["P"]
    conflict = p if p * votes["C"] < 0 else 0
    return {
        **evidence,
        "votes": {**votes, "B": conflict},
        "market": direction(sum(c["forecast_sign"]["H"] for c in cs.values())),
        "past": trailing(cal, m, cs, info["issued_on"]),
    }


def decide(f, latest, ev):
    out = {**f, "E": f["B"], **dict.fromkeys("BCPRYLT", f["H"])}
    a = f["A"]
    s = direction(a)
    if not s or f["H"] != a:
        return out
    p = ev["votes"]["P"]
    local = s * (latest - 1000) < 0
    against = ev["market"] == s
    if local and against and p == -s:
        out["Y"] = -a / 2
    if ev["votes"]["B"] != -s:
        return out
    flags = {
        "B": local and against,
        "C": local,
        "R": local and ev["market"] == -s,
        "P": against,
        "L": local and ev["past"] == s,
    }
    out.update({k: -a / 2 for k, on in flags.items() if on})
    if flags["B"]:
        out["T"] = a / 2
    return out


def comparisons(ledger, key):
    seen = set()
    counts = defaultdict(Counter)
    for t in sorted(ledger):
        ev = ledger[t]
        side = ev["votes"]["B"]
        if not side:
            continue
        base = ev[key]
        group = (
            "missing"
            if base is None
            else "flat"
            if base == 0
            else "agree"
            if side == base
            else "oppose"
        )
        truth = ev["truth"]
        hit = int(side == truth)
        net = hit - int(truth == base) if base is not None else 0
        counts[group].update(n=1, hits=hit, net=net)
        if ev["month"] not in seen:
            counts["first_" + group].update(n=1, hits=hit, net=net)
            seen.add(ev["month"])
    return dict(counts)


class Study(prior.Study):
    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        cal = book[1][0][0][0]
        for w in rows:
            cs = w["cities"]
            head = next(iter(cs.values()))
            ctx = context(clock[w["origin"]], cs, cal, head["shift"])
            for k, c in cs.items():
                f = decide(c["forecast_pct"], c["ticks"][0], ctx)
                cs[k] = {**project(c, f), "shift": ctx}
        return rows

    @staticmethod
    def audit(rows):
        out = prior.Study.audit(rows)
        if len(rows[-1]["cities"]) in (52, 16):
            ledger = out["shift"]["ledger"]
            out["comparisons"] = {k: comparisons(ledger, k) for k in ("market", "past")}
        return out


def reconcile(result, parent, proxy):
    prior.reconcile(result, parent, proxy)
    for stage, data in result.items():
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                q = g["all"]["audit"]["shift"]
                expected = parent[stage][section][name]["all"]["audit"]["shift"][
                    "ledger"
                ]
                if set(q["ledger"]) != set(expected):
                    raise ValueError("different deposit origins")
                for t, ev in q["ledger"].items():
                    if (
                        ev["signals"] != expected[t]["signals"]
                        or ev["truth"] != expected[t]["truth"]
                    ):
                        raise ValueError("changed deposit evidence")
                if name in ("joint", "market16"):
                    z = g["all"]
                    m = z["audit"]["comparisons"]["market"]
                    data["checks"][name + "_market"] = (
                        m.get("oppose", {}).get("net", 0) > 0
                        and z["pairs"]["B-Y"]["net"] > 0
                    )
