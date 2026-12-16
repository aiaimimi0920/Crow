"""Cross-market repricing in the fixed early pools. No outcomes enter the vote."""

from .city_direction import direction
from .city_early_cross_source import EXTRA, PEERS
from .city_resale_era import labels, local
from .run_city_resale_era import verify

ARMS = "PARU"


def same(a, b):
    return direction(a - 1000) if direction(a - 1000) == direction(b - 1000) else 0


def state(resale, new):
    rm, ry = resale[:2]
    nm, ny = new[:2]
    return same(ry, ny), same(rm, nm), direction(rm - 1000)


def ballot(values, d):
    cohort = [v for v in values if v[0] == d]
    n = len(cohort)
    return {
        "size": len(values),
        "aligned": n,
        "pair": -d * sum(v[1] for v in cohort),
        "resale": -d * sum(v[2] for v in cohort),
        "unrestricted": -d * sum(v[1] for v in values),
    }


def calls(l, own, vote):
    d = direction(l)
    out = dict.fromkeys(ARMS, l)
    if not d or own is None or own[0] != d:
        return out
    majority = 2 * vote["aligned"] > vote["size"]
    paired = majority and vote["pair"] >= 2
    if paired:
        out["A"] = -l / 2
    if own[1] != d:
        for a, ok in (
            ("P", paired),
            ("R", majority and vote["resale"] >= 2),
            ("U", vote["unrestricted"] >= 2),
        ):
            if ok:
                out[a] = -l / 2
    return out


def at_month(calendar, m, issued):
    row = calendar[m]
    if row["public_by_day"] > issued:
        raise ValueError("unpublished prices")
    t = row["ticks"]
    if "new" not in t:
        if m not in ("2011-08", "2012-02"):
            raise ValueError("missing commercial series")
        return {}
    if t["resale"].keys() != t["new"].keys():
        raise ValueError("different cities")
    return {k: state(v, t["new"][k]) for k, v in t["resale"].items()}


def decide(values, bases, secondary):
    pools = {"main": PEERS, "other": EXTRA}
    votes = (
        {
            name: {str(d): ballot([values[k] for k in keys], d) for d in (-1, 1)}
            for name, keys in pools.items()
        }
        if values
        else {}
    )
    out = {}
    for k, (n, l) in bases.items():
        name = "other" if k in secondary else "main"
        if k in pools[name]:
            raise ValueError("self vote")
        d = direction(l)
        own = values[k] if values else None
        vote = votes[name][str(d)] if d and values else None
        f = {"N": n, "L": l, **calls(l, own, vote)}
        signs = {a: direction(x) for a, x in f.items()}
        if len(set(map(bool, signs.values()))) != 1:
            raise ValueError("changed coverage")
        out[k] = {"forecast_pct": f, "forecast_sign": signs, "state": own}
    return out, votes


def replay(g, cal, calendar, extra, lag, clocks):
    tape = []
    secondary = set(g["groups"]["market16"])
    if not set(PEERS) <= secondary or set(EXTRA) & secondary:
        raise ValueError("voter overlap")
    for i, (w, clock) in enumerate(zip(g["windows"], clocks, strict=True)):
        local_calls = local(cal, w, lag)
        m = w["reference_month"]
        values = at_month(calendar, m, w["issued_on"])
        bases = {
            k: (c["forecast_pct"]["N"], c["forecast_pct"]["L"])
            for k, c in w["cities"].items()
        }
        if i < 19:
            bases.update(
                {k: (local_calls[k], local_calls[k]) for k in (*EXTRA, *PEERS)}
            )
        predictions, votes = decide(values, bases, secondary)
        # Reconstruct the target independently only after the calls are fixed.
        truth = labels(cal, clock)
        if any(w[k] != clock[k] for k in ("origin", "issued_on", "reference_month")):
            raise ValueError("different research clock")
        verify(
            {**clock, "cities": w["cities"]},
            clock,
            truth,
            local_calls if i < 19 else None,
        )
        if i < 19:
            verify(extra[i], clock, truth, local_calls)
        for k, c in predictions.items():
            value = truth[k] if i < 19 else w["cities"][k]["observed_pct"]
            if k in w["cities"] and direction(value) != w["cities"][k]["observed_sign"]:
                raise ValueError("different target sign")
            c.update(observed_pct=value, observed_sign=direction(value))
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": predictions,
                "votes": votes,
            }
        )
    return tape
