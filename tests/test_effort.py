from leancite.effort import for_priority


def test_priority_zero_is_the_most_urgent_not_a_missing_one():
    assert [for_priority(p) for p in (0, 1, 3)] == ["high"] * 3
    assert [for_priority(p) for p in (4, 9, None)] == ["low"] * 3
