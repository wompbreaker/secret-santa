"""The Secret Santa draw."""

import random
from collections.abc import Sequence

MIN_PARTICIPANTS = 3


def make_assignments(
    participant_ids: Sequence[str], rng: random.Random | None = None
) -> list[tuple[str, str]]:
    """Return (giver, receiver) pairs where everyone gives and receives exactly once.

    The participants are shuffled into a ring and each one gives to the next, so
    nobody can draw themselves and no retries are needed. A ring also rules out
    two people swapping gifts with each other (for 3+ people).
    """
    ids = list(participant_ids)
    if len(set(ids)) != len(ids):
        raise ValueError("participant ids must be unique")
    if len(ids) < MIN_PARTICIPANTS:
        raise ValueError(f"need at least {MIN_PARTICIPANTS} participants, got {len(ids)}")

    # SystemRandom: the draw must not be reproducible from a seed.
    (rng or random.SystemRandom()).shuffle(ids)
    return [(ids[i], ids[(i + 1) % len(ids)]) for i in range(len(ids))]
