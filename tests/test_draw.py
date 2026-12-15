import random

import pytest

from secret_santa.draw import make_assignments


@pytest.mark.parametrize("n", [3, 4, 5, 10, 50])
def test_everyone_gives_and_receives_exactly_once(n):
    ids = [f"p{i}" for i in range(n)]
    for seed in range(50):
        pairs = make_assignments(ids, random.Random(seed))
        givers = [g for g, _ in pairs]
        receivers = [r for _, r in pairs]
        assert sorted(givers) == sorted(ids)
        assert sorted(receivers) == sorted(ids)


def test_nobody_draws_themselves_or_swaps_with_someone():
    ids = [f"p{i}" for i in range(6)]
    for seed in range(200):
        pairs = dict(make_assignments(ids, random.Random(seed)))
        for giver, receiver in pairs.items():
            assert giver != receiver
            assert pairs[receiver] != giver


def test_result_is_a_single_ring():
    ids = [f"p{i}" for i in range(8)]
    pairs = dict(make_assignments(ids, random.Random(1)))
    seen, current = set(), ids[0]
    while current not in seen:
        seen.add(current)
        current = pairs[current]
    assert seen == set(ids)


def test_is_random_not_just_input_order():
    ids = [f"p{i}" for i in range(6)]
    results = {tuple(make_assignments(ids, random.Random(seed))) for seed in range(30)}
    assert len(results) > 1


def test_default_rng_works():
    assert len(make_assignments(["a", "b", "c"])) == 3


@pytest.mark.parametrize("ids", [[], ["a"], ["a", "b"]])
def test_too_few_participants(ids):
    with pytest.raises(ValueError, match="at least 3"):
        make_assignments(ids)


def test_duplicate_ids_rejected():
    with pytest.raises(ValueError, match="unique"):
        make_assignments(["a", "a", "b"])


def test_does_not_mutate_input():
    ids = ["a", "b", "c", "d"]
    make_assignments(ids, random.Random(0))
    assert ids == ["a", "b", "c", "d"]
