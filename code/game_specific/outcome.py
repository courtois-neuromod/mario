"""How a repetition ended, decided from the game engine rather than from heuristics.

The labels, shared by the CNeuroMod videogame datasets:

    cleared      the player left the level alive: by its end, or by a warp
    failed       the repetition ended on the loss of the last life
    interrupted  the recording stops in the middle of play

The label says how the repetition ended, not why. The cause of a failure is the last
``PlayerDied/*`` event of the repetition, and a warp exit has a ``LevelExited/Warp``
event instead of ``LevelCompleted``.

**mario / mariostars.** The end of a level and a warp exit are read by the two functions
that give the ``LevelCompleted`` and ``LevelExited/Warp`` events
(``generator.completion_frame``, ``generator.warp_frame``), so a repetition is ``cleared``
exactly when it has one of these events. The end of a level is the engine's flagpole
slide or its ``PlayerEndLevel`` routine (``GameEngineSubroutine`` == 4 or 5); a level
without a flagpole, which ends at an axe, goes straight to the second. ``jump_airborne ==
3`` (Player_State $001D) is not used: it is the flagpole slide *and* the vine climb, and
it never fires on castle levels.
"""

from __future__ import annotations

from .generator import completion_frame, warp_frame


def smb1_outcome(repvars: dict, engine_var: str = "player_state") -> str:
    """Outcome for Super Mario Bros, on either port.

    * ``cleared``: the level ended (``generator.completion_frame``: the engine entered
      the flagpole slide or its end-of-level routine); or the player took a warp zone,
      which ends the repetition in another world (``generator.warp_frame``).
    * ``failed``: the life counter is below zero on the last frame. A repetition spans
      all the player's lives, and the recording stops on the frame the last one is lost.
    * ``interrupted``: neither. The recording stops in the middle of play, with lives
      left.

    ``unknown`` is returned when the variables it needs were not recorded.

    Args:
        engine_var: ``player_state`` on the NES, ``player_action_state`` on the SNES.
            Both hold the same GameEngineSubroutine enumeration.
    """
    try:
        lives = repvars["lives"]
        if completion_frame(repvars, engine_var) is not None:
            return "cleared"
        if lives[-1] < 0:
            return "failed"
        return "interrupted" if warp_frame(repvars, engine_var) is None else "cleared"
    except (KeyError, IndexError, TypeError):
        return "unknown"


def outcome(repvars: dict) -> str:
    """Outcome of one repetition."""
    return smb1_outcome(repvars, "player_state")
