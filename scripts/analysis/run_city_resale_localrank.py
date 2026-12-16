"""Compare donor-centred forecasts and same-call city rankings."""

from statistics import mean

from .city_decay_stability import blocks
from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_resale_distill_score import separated
from .city_resale_localrank import replay
from .city_reversal_metrics import paired
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-distill-20261215-v1.json"
PARENT_SHA = "89bc2dc739078e217b218808114ab26c793f5f43204bdb9fedcf08668ab5ec8d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALRANK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b077f8a9b05203ed0c734f9b2e05b4c694ed08d142f68b51d463727098c05db0"


def ordering(seq):
    rates: dict[str, list[float]] = {a: [] for a in "LBRTD"}
    total = 0
    for w in seq:
        wins = dict.fromkeys(rates, 0.0)
        n = 0
        for sign in (-1, 1):
            batch = [
                (
                    c["observed_sign"],
                    [
                        c["forecast_pct"]["L"],
                        c["estimate"]["B"][0],
                        c["estimate"]["R"][0],
                        *c["raw"][:2],
                    ],
                )
                for c in w["cities"].values()
                if c["forecast_sign"]["L"] == sign
            ]
            for up in (v for y, v in batch if y == 1):
                for down in (v for y, v in batch if y == -1):
                    n += 1
                    for a, x, z in zip(rates, up, down, strict=True):
                        wins[a] += (x > z) + 0.5 * (x == z)
        if n:
            total += n
            for a, series in rates.items():
                series.append(wins[a] / n)
    return {
        "pairs": total,
        "months": len(rates["L"]),
        "win_rate": {a: mean(v) if v else None for a, v in rates.items()},
    }


def summary(seq):
    cells = [c for w in seq for c in w["cities"].values()]
    return {
        "start": seq[0]["origin"],
        "months": len(seq),
        "n": len(cells),
        "scores": {a: scores(cells, a) for a in "NLBRAF"},
        "pairs": {a + "-" + b: paired(cells, a, b) for a in "BRAF" for b in "NL"},
        "spaced": separated(seq, "R"),
    }


def uncertainty(seq):
    diff: dict[str, list[float]] = {}
    for w in seq:
        rows = w["cities"].values()
        diff.setdefault("hits_R", []).append(
            100 * mean(int(hit(c, "R")) - int(hit(c, "L")) for c in rows)
        )
        for a in "RAF":
            diff.setdefault("mae_" + a, []).append(
                mean(error(c, a) - error(c, "L") for c in rows)
            )
    return {str(k): blocks(diff, k) for k in (12, 24)}


def report(tape, key, members, prior):
    base = tape if key == "primary" else tape[19:]
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in base]
    fit = [w for w in seq if w["fit"]["months"] >= 24]
    if not fit or fit != seq[-len(fit) :]:
        raise ValueError("unmatched fitting period")
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "fit": summary(fit),
        "ordering": ordering(fit),
    }
    for tag in ("all", "recent"):
        for a in "NL":
            if z[tag]["scores"][a] != prior[tag]["scores"][a]:
                raise ValueError("benchmark drift")
    if key in ("primary", "joint"):
        z["blocks"] = uncertainty(fit)
    if key == "primary":
        z["without_bj"] = summary(
            [
                {**w, "cities": {k: c for k, c in w["cities"].items() if k != "北京"}}
                for w in fit
            ]
        )
    return z


def passes(results, arm):
    for key in ("primary", "joint", "external", "market16"):
        z = results[key]
        for tag in ("all", "fit", "recent"):
            if arm == "A":
                if z[tag]["pairs"]["A-L"]["mae_delta_pp"] >= 0:
                    return False
            elif key in ("primary", "joint"):
                for a in "NL":
                    p = z[tag]["pairs"][arm + "-" + a]
                    if p["net"] <= 0 or p["mae_delta_pp"] > 0:
                        return False
            elif tag == "fit" and z[tag]["pairs"][arm + "-L"]["net"] <= 0:
                return False
        if (
            arm != "A"
            and key in ("primary", "joint")
            and z["fit"]["spaced"]["net"] <= 0
        ):
            return False
    if arm == "A":
        return True
    j = results["joint"]["fit"]["scores"]
    return (
        j[arm]["hits"] > j["B"]["hits"]
        and results["primary"]["without_bj"]["pairs"][arm + "-L"]["net"] > 0
    )


def build():
    doc, proxy, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {}
    for s in ("initial", "revision"):
        g = doc["publication_proxy"][s]
        clock = {w["origin"]: w["label_ready"] for w in proxy["primary"][s]["windows"]}
        groups = g["groups"]
        tape = replay(g["windows"], clock, groups["donors"])
        stats = {k: report(tape, k, v, g["results"][k]) for k, v in groups.items()}
        results[s] = {
            "windows": tape,
            "results": stats,
            "groups": groups,
            "checks": {a: passes(stats, a) for a in "RFA"},
        }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localrank"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        passed=any(all(g["checks"][a] for g in results.values()) for a in "RF"),
        magnitude_passed=all(g["checks"]["A"] for g in results.values()),
    )
    return out


if __name__ == "__main__":
    run(build)
