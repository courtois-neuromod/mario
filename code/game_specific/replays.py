"""The Super Mario Bros. parts of the replay pipeline (:mod:`videogames_utils.replays`): the
game's own ``_summary.json`` fields and the protocol phases.

The counts of ``SUMMARY_COUNTS`` are numbers of rows of the repetition's events, so the
summary and the events cannot disagree on them. ``LivesLost`` is read from the life counter.
"""

from __future__ import annotations

import numpy as np

from .generator import FRAME_RATE


#: Count field of the summary -> the rows it counts (a name ending with ``/`` is a family),
#: in the order the fields are written. ``validation.py`` checks each count against the
#: rows of the events file.
SUMMARY_COUNTS = {
    # Hits that cost a power-up or a life. A fall or a timeout is not a hit.
    "HitsTaken": ("PlayerDamaged", "PlayerDied/Enemy",
                  "PlayerDamaged/", "PlayerDied/Enemy/"),
    # Enemies defeated, whatever the method.
    "EnemiesDefeated": ("EnemyDefeated/",),
    # Stomps on an enemy: those that defeat it and those that leave it in play (a Koopa or
    # a Buzzy Beetle into its shell, a moving shell stopped, the wings of a Koopa removed).
    "EnemiesStomped": ("EnemyDefeated/Stomp/", "EnemyHit/"),
    # The game's counter restarts at 0 when it reaches 100; the field does not.
    "CoinsCollected": ("ItemCollected/Coin",),
    # Mushrooms, fire flowers and stars. A 1-Up grants a life and is counted separately.
    "PowerupsCollected": ("ItemCollected/Mushroom", "ItemCollected/FireFlower",
                          "ItemCollected/Star", "ItemCollected/Powerup"),
    "BricksSmashed": ("BlockSmashed",),
}


def count_rows(events, *prefixes) -> int:
    """Rows of the repetition's events whose type is, or starts with, one of ``prefixes``
    (a prefix ends with ``/``)."""
    if not len(events):
        return 0
    types = events["trial_type"].astype(str)
    exact = tuple(p for p in prefixes if not p.endswith("/"))
    families = tuple(p for p in prefixes if p.endswith("/"))
    return int((types.isin(exact) | (types.str.startswith(families) if families else False)).sum())


def lives_lost(lives) -> int:
    """Lives lost during the repetition: the decrements of the life counter. A 1-up does
    not cancel a death. Each ``PlayerDied/*`` event is followed by one decrement, unless
    the recording stops before the game takes the life (never in this dataset)."""
    return sum(1 for before, after in zip(lives, lives[1:]) if after < before)


def distance_traveled(repvars) -> int:
    """How far into the level the player got, in pixels: the farthest position of the
    screen's left edge, from where it was on the first frame. After a death the level
    restarts further back, so this is not where the repetition ended.

    The whole repetition is read, the walk from the flagpole to the castle included. The
    mariostars dataset stops at the flagpole: see ``code/replays/README.md``."""
    scroll = [256 * page + x for page, x in zip(repvars["xscrollHi"], repvars["xscrollLo"])]
    return max(scroll) - scroll[0]


def summary(repvars: dict, events) -> dict:
    """The game's fields of a repetition's ``_summary.json``."""
    duration = len(repvars["score"]) / FRAME_RATE
    distance = distance_traveled(repvars)
    return {
        # `score` holds the digits on screen without the last one, which is always 0.
        "ScoreGained": 10 * (repvars["score"][-1] - repvars["score"][0]),
        "LivesLost": lives_lost(repvars["lives"]),
        **{field: count_rows(events, *names) for field, names in SUMMARY_COUNTS.items()},
        "DistanceTraveled": distance,
        "AverageSpeed": distance / duration,
    }


def phases(repetitions):
    """Discovery while a run plays a single level (levels in game order, repeated),
    practice once runs mix levels (pseudo-random order, one repetition each)."""
    return np.where(repetitions["run_levels"] == 1, "discovery", "practice")
