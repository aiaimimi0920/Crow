"""Find exchangeable city pairs without treating adjacent targets as replications."""

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from itertools import product

from .city_resale_stockyear import latest


def extra(t, closes, gj):
    selected = {}
    if r := closes.get(t[:7]):
        vals = {
            k: m
            for k, (_, _, d, m, y) in r["rows"].items()
            if d and d > 0 and None not in (m, y)
        }
        if len(vals) >= 5:
            selected["close"] = (r["id"], "wind", vals)
    if r := latest(gj, date.fromisoformat(t)):
        vals = {k: v[0] for k, v in r["demand"].items()}
        if len(vals) >= 5:
            selected["gj"] = (r["code"], r["vendor"], vals)
    return selected


def separated(months):
    # All intervals have equal length, so earliest finish is optimal.
    kept = []
    for m in sorted(months):
        if not kept or m >= kept[-1] + 6:
            kept.append(m)
    return kept


def compare(rows, primary):
    """rows: month number, vendor, city -> (outcome, A in pp, change)."""
    wins = defaultdict(list)
    n = 0
    for m, vendor, cells in rows:
        n += len(cells)
        up = [k for k, c in cells.items() if c[0] == 1]
        down = [k for k, c in cells.items() if c[0] == -1]
        for a, b in product(up, down):
            _, x, p = cells[a]
            _, y, q = cells[b]
            wins[a, b].append((m, vendor, x - y, p - q if p is not None else None))
    pairs = Counter()
    calendars = set()
    close = linked = total = 0
    signs = {"A": Counter(), "change": Counter(), "same_vendor_change": Counter()}

    def vote(name, v):
        signs[name]["positive" if v > 0 else "negative" if v < 0 else "tie"] += 1

    for (a, b), seq in wins.items():
        if a >= b:
            continue
        for (i, vi, x, p), (j, vj, y, q) in product(seq, wins.get((b, a), [])):
            if abs(i - j) < 6:
                close += 1
                continue
            total += 1
            pairs[a + "/" + b] += 1
            calendars.add((min(i, j), max(i, j)))
            linked += a in primary or b in primary
            vote("A", x + y)
            if p is not None and q is not None:
                vote("change", p + q)
                if vi == vj:
                    vote("same_vendor_change", p + q)
    months = {m for ij in calendars for m in ij}
    return {
        "n": n,
        "overlap": close,
        "disjoint": total,
        "touch_primary": linked,
        "city_pairs": dict(sorted(pairs.items())),
        "date_pairs": len(calendars),
        "months": sorted(months),
        "spaced": separated(months),
        "signs": {k: dict(v) for k, v in signs.items()},
    }


def audit(windows, groups, local, editions, universe):
    primary = set(groups["primary"])
    ids = {k: set(groups[k]) for k in ("primary", "joint", "market16")}
    ids["combined"] = ids["joint"] | ids["market16"]
    if not universe <= ids["combined"]:
        raise ValueError("unexpected monthly city")
    panels = {
        k: []
        for k in ("monthly", "weekly", "close", "gj", "full11", "full68", "history")
    }
    for w, ref in zip(windows, local, strict=True):
        t = w["origin"]
        if t != ref["origin"] or t[8:] != "12" or t > w["issued_on"]:
            raise ValueError("mismatched origin")
        year, month = map(int, t[:7].split("-"))
        base = dict.fromkeys(ref["rows"])
        options = dict(editions.get(t, {}), history=(None, None, base))
        if t >= "2021-09-12":
            options.update(
                full11=(None, None, dict.fromkeys(universe)), full68=(None, None, base)
            )
        for source, (_, vendor, changes) in options.items():
            cells = {}
            for k in changes.keys() & base.keys():
                c = w["cities"][k]
                f = c["forecast_pct"]["A"]
                cells[k] = (
                    c["forecast_sign"]["A"],
                    c["observed_sign"],
                    Decimal(str(f)),
                    changes[k],
                )
            panels[source].append((year * 12 + month - 1, vendor, cells))

    def measure(panel, members, h):
        return compare(
            [
                (
                    m,
                    v,
                    {k: r[1:] for k, r in cells.items() if k in members and r[0] == h},
                )
                for m, v, cells in panel
            ],
            primary,
        )

    return {
        name: {
            direction: {g: measure(panel, members, h) for g, members in ids.items()}
            for direction, h in (("down", -1), ("up", 1))
        }
        for name, panel in panels.items()
    }
