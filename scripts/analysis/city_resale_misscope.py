"""Paired display audit and ex-post attribution, never a forecast selector."""

from collections import Counter, defaultdict

from .city_direction import direction
from .city_direction_metrics import hit, scores


def shown(value):
    return direction(value) if abs(value) >= 0.005 else 0


def display(cells, arm):
    raw = scores(cells, arm)
    signs = [shown(c["forecast_pct"][arm]) for c in cells]
    return {
        "raw": raw,
        "directional_n": sum(s != 0 for s in signs),
        "zero": signs.count(0),
        "directional_hits": sum(
            s != 0 and s == c["observed_sign"]
            for s, c in zip(signs, cells, strict=True)
        ),
    }


def changed(cells, ref):
    counts = {"visible": Counter(), "zero_side": Counter()}
    for c in cells:
        f = c["forecast_pct"]
        if direction(f[ref]) == direction(f["J"]):
            continue
        key = "visible" if shown(f[ref]) and shown(f["J"]) else "zero_side"
        counts[key].update(
            n=1,
            gained=int(hit(c, "J")),
            lost=int(hit(c, ref)),
            net=int(hit(c, "J")) - int(hit(c, ref)),
        )
    return counts


def majority(votes, own):
    n = votes.total() - 1
    if n < 1 or votes[own] < 1:
        raise ValueError("invalid peer count")
    for s in (1, -1):
        if 3 * (votes[s] - int(s == own)) >= 2 * n:
            return s
    return 0


def attribution(actual, predicted, y):
    if actual == -y:
        return "against_market"
    if not actual:
        return "mixed"
    return "collective" if predicted == -y else "aligned_other"


def peer_book(rows):
    book = {}
    for w in rows:
        t, cs = w["origin"], w["cities"]
        if t in book:
            raise ValueError("duplicate market month")
        book[t] = (
            w,
            Counter(c["observed_sign"] for c in cs.values()),
            Counter(c["forecast_sign"]["J"] for c in cs.values()),
        )
    return book


def large_moves(rows, book):
    result = {k: defaultdict(Counter) for k in ("category", "city", "origin", "side")}
    ledger = []
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            y, j = c["observed_sign"], c["forecast_sign"]["J"]
            category = "unavailable"
            if t in book:
                market, actual, predicted = book[t]
                other = market["cities"][k]
                if (
                    market["issued_on"] != w["issued_on"]
                    or other["observed_pct"] != c["observed_pct"]
                    or other["forecast_pct"]["J"] != c["forecast_pct"]["J"]
                ):
                    raise ValueError("misaligned peer panel")
                category = attribution(majority(actual, y), majority(predicted, j), y)
            elif t >= min(book):
                raise ValueError("missing market month")
            if abs(c["observed_pct"]) < 1:
                continue
            if j != y:
                ledger.append(
                    [t, k, category, c["forecast_pct"]["J"], c["observed_pct"]]
                )
            for group, key in zip(
                result.values(), (category, k, t, str(y)), strict=True
            ):
                group[key].update(
                    n=1,
                    missed=int(j != y),
                    abstained=int(j == 0),
                    n_missed=int(not hit(c, "N")),
                    l_missed=int(not hit(c, "L")),
                )
    return {**result, "ledger": ledger}


def evaluate(rows, book, prior):
    result = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        cells = [c for w in batch for c in w["cities"].values()]
        displays = {arm: display(cells, arm) for arm in "NLJ"}
        for k, z in displays.items():
            if z["raw"] != prior[tag]["scores"][k]:
                raise ValueError("unmatched raw scores")
        moves = {k: changed(cells, k) for k in "NL"}
        for k, counts in moves.items():
            if (
                sum(v["net"] for v in counts.values())
                != prior[tag]["pairs"]["J-" + k]["net"]
            ):
                raise ValueError("unmatched net")
        result[tag] = {
            "display": displays,
            "changes": moves,
            "large": large_moves(batch, book),
        }
    return result
