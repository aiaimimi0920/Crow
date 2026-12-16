from scripts.analysis.city_resale_unlock import evidence, release, separate


def test_compare_fast_deletion_bounds_with_literal_deletions():
    for n in (16, 52):
        for a in (2 * n // 3, 2 * n // 3 + 1, 2 * n // 3 + 2, n):
            for b in (0, 2 * n // 3 - 1, 2 * n // 3, 2 * n // 3 + 1):
                v = [(-int(i < a), -int(i < b)) for i in range(n)]

                def crosses(votes):
                    return (
                        3 * sum(x == -1 for x, _ in votes)
                        >= 2 * len(votes)
                        > 3 * sum(y == -1 for _, y in votes)
                    )

                stable = crosses(v) and all(
                    crosses(v[:j] + v[j + 1 :]) for j in range(n)
                )
                assert release(v, 1) == (
                    "stable" if stable else "edge" if crosses(v) else "none",
                    a,
                    b,
                )


def event(i, held=False, tag="stable", gain=1, s=1):
    return [i, "a", s, held, tag, 12, 8, gain, -0.1]


def test_exclude_both_directions_of_overlap_and_all_interventions():
    data = [event(i) for i in (0, 1, 6, 11, 12)] + [
        event(6, True, "edge"),
        event(18, True, "none"),
    ]
    r = separate(data)
    assert r["stable"]["selected"] == [[0, 1], [12, 1]]
    assert r["stable"]["n"] == 2
    assert r["edge"]["mae_delta_pp"] is None


def test_month_direction_then_time_without_optimizing_start():
    z = evidence(
        [event(7), event(0, gain=-1), event(0, gain=-1), event(0, s=-1), event(5)]
    )
    assert z["selected"] == [[0, 0], [7, 1]]
    assert z["segment_mean"] == 0.5
    assert z["gained"] == 3 and z["lost"] == 2
