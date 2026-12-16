"""Pool matured switches of two forecasts without double-weighting a city-month."""

from collections import Counter

from . import city_resale_switchblocks as prior
from . import city_resale_switchvalue as value
from .city_fold_harness import TRAIN, project
from .city_resale_crossfitprice import source_pool
from .city_resale_identity import histories


def mix(left, right):
    shared = left.keys() & right.keys()
    pooled = []
    for batch in (left, right):
        for k, r in batch.items():
            pooled.extend([r] * (1 if k in shared else 2))
    return pooled, len(shared)


def settle(cal, t, batch, pool, info):
    keys = [k for k in batch if k in pool]
    return dict(zip(keys, value.outcomes(cal, t, batch, pool, info), strict=True))


class Pool:
    def __init__(self):
        self.all = prior.Blocks()
        self.fill = value.Fit()
        self.added = 0
        self.shared = 0

    def add(self, t, own, other):
        rows, n = mix(own, other)
        self.shared += n
        self.added += int(not own and bool(other))
        self.all.add(t, rows)
        self.fill.add(t, list((own or other).values()))

    def estimate(self, x, original):
        if (
            self.all.months != self.fill.months
            or len(self.all.months) != original[0] + self.added
        ):
            raise ValueError("inconsistent pooled dates")
        months = self.all.months
        block = self.all.evaluate(
            x, (len(months), months[-1] if months else None, self.all.estimate(x))
        )
        if block[1] < original[1]:
            raise ValueError("reduced minimum switch coverage")
        filler = self.fill.estimate(x)
        return block, [
            self.added,
            self.shared,
            bool(original[3]),
            prior.average(filler) if filler else None,
        ]


def decide(f, record):
    out = {**f, **dict.fromkeys("BPLRT", f["H"]), "Y": f["R"], "C": f["B"]}
    if not record:
        return out, None
    (_, _, full, floor), (_, _, original, fill) = record
    if not full:
        return out, "cold"
    if not floor:
        return out, "short"
    b = min(prior.average(full)) > 0
    stable = b and min(floor["avg"]) > 0
    rules = {
        "B": b,
        "L": stable,
        "R": min(fill) > 0,
        "P": b and original,
        "T": b and not original,
    }
    out.update({k: -f["A"] / 2 for k, on in rules.items() if on})
    return out, "kept" if b else "negative"


def series(cache, name, clock, cal):
    def index(stage):
        return {w["origin"]: w["cities"] for w in cache[name][stage]}

    old, new = index("initial"), index("revision")
    if old.keys() != new.keys():
        raise ValueError("unmatched pooled clocks")
    return {t: value.features(old[t], cs, clock[t], cal) for t, cs in new.items()}


class Study(prior.Study):
    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        (stage, seq, panels), extra = book
        if stage == "initial":
            return rows
        name = "market" + str(len(ids)) if windows is panels["current"] else "joint"
        cal = extra[0][0][0]
        if name == "joint":
            self.pooled = (
                cal,
                ids,
                {j: series(self.cache, j, clock, cal) for j in ("joint", "market52")},
            )
        source, groups, tapes = self.pooled
        if name == "market16":
            pools = {"transfer": source_pool(groups, ids)}
            tape = series(self.cache, name, clock, cal)
        else:
            if source is not cal or groups != ids:
                raise ValueError("unmatched common cities")
            pools = {
                g: {k for k, v in ids.items() if v in TRAIN and v != g}
                for g in set(ids.values())
            }
            tape = tapes[name]
        own = "joint" if name == "joint" else "market52"
        other = "joint" if own == "market52" else "market52"
        schedule = seq[stage]
        if any(
            list(a) != [w["origin"] for w in schedule] for a in (tape, *tapes.values())
        ):
            raise ValueError("unmatched pooled dates")
        fits = {g: Pool() for g in pools}
        cursor = 0
        for w, end in zip(rows, histories(schedule), strict=True):
            t = w["origin"]
            while cursor < end:
                u = schedule[cursor]["origin"]
                for group, fit in fits.items():
                    pair = [
                        settle(source, u, tapes[key][u], pools[group], clock[t])
                        for key in (own, other)
                    ]
                    fit.add(u, *pair)
                cursor += 1
            for k, c in w["cities"].items():
                fit = fits["transfer" if name == "market16" else ids[k]]
                if (k in tape[t]) != (c["block"] is not None):
                    raise ValueError("changed switch sample")
                ev = fit.estimate(tape[t][k][1], c["block"]) if k in tape[t] else None
                f, reason = decide(c["forecast_pct"], ev)
                w["cities"][k] = {
                    **project(c, f),
                    "block": ev[0] if ev else None,
                    "reason": reason,
                    "pool": ev[1] if ev else None,
                }
        return rows

    @staticmethod
    def audit(rows):
        out = prior.Study.audit(rows)
        events = []
        parts = Counter()
        for w in rows:
            t = w["origin"]
            for k, c in w["cities"].items():
                if not c.get("pool"):
                    continue
                added, shared, original, fill = c["pool"]
                events.append([t, k, added, shared, original, fill])
                if c["block"][3]:
                    parts["existing" if original else "added"] += 1
                if c["reason"] == "kept":
                    gain = -c["observed_sign"] * c["forecast_sign"]["A"]
                    if t[:7] != "2023-03":
                        parts["outside"] += gain
                    if c["forecast_sign"]["L"] != c["forecast_sign"]["H"]:
                        parts["stable"] += gain
        out["pool"] = {"records": events, "parts": dict(parts)}
        return out


def reconcile(result, parent, proxy):
    for stage, data in result.items():
        data["checks"]["source_risk"] = parent[stage]["checks"]["source_risk"]
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                if stage == "initial":
                    if any(
                        g["all"]["scores"][a] != g["all"]["scores"]["H"]
                        for a in "BCYPTLR"
                    ):
                        raise ValueError("modified initial guard")
                    continue
                for period in ("all", "recent"):
                    z = g[period]
                    diff = z["pairs"]["B-H"]
                    v = z["audit"]["blocks"]
                    if v["parts"].get("kept", {}).get("net", 0) != diff["net"] or any(
                        z["pairs"]["P-H"][field] + z["pairs"]["T-H"][field]
                        != diff[field]
                        for field in ("lost", "gained", "net")
                    ):
                        raise ValueError("unaccounted switch")
                    data["checks"][name + "_" + period + "_revision"] = (
                        diff["net"] >= int(name != "market52")
                        and diff["mae_delta_pp"] <= 0
                    )
                if name in ("joint", "market16"):
                    z = g["all"]
                    v = z["audit"]["blocks"]
                    data["checks"][name + "_stable"] = (
                        min(
                            v["drop_city"],
                            v["drop_origin"],
                            v["drop_year"],
                            *(z["pairs"]["B-" + a]["net"] for a in "RY"),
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
                g["unique"] = {"B": prior.distinct(rows, "B", False)}
                if name != "market52":
                    u = g["unique"]["B"]
                    data["checks"][name + "_unique"] = (
                        min(u["drop_city"], u["drop_month"]) > 0
                        and u["mae_delta_pp"] <= 0
                    )
