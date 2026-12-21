"""Rule tests for the mario event generator, on synthetic variables.

Run from the dataset root:

    pytest code/tests/test_rules.py

Each test writes the variables of a short repetition by hand and checks the rows the generator
gives for them. The tests cover the rules of ``code/game_specific/generator.py``, of the summary
and of the outcome, one case at a time. No file of the dataset is read, so the tests run on a
clone without the annex content.
"""

import os.path as op
import sys

from videogames_utils.events.game import load_game

sys.path.insert(0, op.dirname(__file__))
from synthetic import rows, series  # noqa: E402

DATAPATH = op.abspath(op.join(op.dirname(__file__), "..", ".."))
GAME = load_game(DATAPATH)

PLAY, DEATH, LOSE_LIFE = 8, 11, 6


def blank(n, **variables):
    """A repetition of ``n`` frames of normal play as Small Mario with nothing on screen."""
    v = {"coins": [0] * n, "player_state": [PLAY] * n, "lives": [2] * n,
         "player_status": [0] * n, "time": [300] * n, "score": [0] * n,
         "player_y_screen": [1] * n}
    v.update(variables)
    return v


def test_blank_repetition():
    events = GAME.generate(blank(120))
    assert rows(events, "LevelStarted") == [("LevelStarted", 0, 0)]
    assert rows(events, "Screen") == [("Screen/Gameplay", 0, 119)]
    assert rows(events, "PlayerState") == [("PlayerState/Small", 0, 119)]
    assert rows(events, "PlayerDied") == []


def test_death_with_the_timer_at_zero_is_a_timeout():
    n = 300
    engine = series(n, PLAY, (100, 199, DEATH), (200, 210, LOSE_LIFE))
    events = GAME.generate(blank(n, player_state=engine, time=series(n, 300, (76, n, 0))))
    assert rows(events, "PlayerDied") == [("PlayerDied/Timeout", 100, 100)]


def test_the_time_up_screen_belongs_to_the_death():
    n = 700
    engine = series(n, PLAY, (100, 199, DEATH), (200, 200, LOSE_LIFE), (201, 510, 0))
    events = GAME.generate(blank(n, player_state=engine, time=series(n, 300, (76, 510, 0))))
    assert rows(events, "Screen")[1:] == [("Screen/Death", 100, 345), ("Screen/LevelIntro", 346, 510),
                                          ("Screen/Gameplay", 511, 699)]


def test_death_with_time_left_is_an_enemy_death():
    n = 300
    engine = series(n, PLAY, (100, 199, DEATH), (200, 210, LOSE_LIFE))
    events = GAME.generate(blank(n, player_state=engine))
    assert rows(events, "PlayerDied") == [("PlayerDied/Enemy", 100, 100)]


# ------------------------------------------------------------------ enemies: defeats and hits

GOOMBA, GREEN_KOOPA, RED_KOOPA_DEMOTED, LAKITU, RED_PARATROOPA, GREEN_PARATROOPA = 0x06, 0x00, 0x01, 0x11, 0x0F, 0x0E
SQUASHED, STOMPED_OFF, KNOCKED_OFF, SHELL_MOVING, SHELL_AIRBORNE = 0x04, 0x20, 0x22, 0x84, 0xC4


def enemy(n, slot, ids, states, first=10, last=None):
    """Variables of one enemy slot: the object is in the picture from ``first`` to ``last``,
    with the given id and state series (a value, or a list of ``(start, stop, value)`` spans
    over a default of the first span's value before it)."""
    last = n - 1 if last is None else last

    def full(spec):
        return [spec] * n if isinstance(spec, int) else series(n, spec[0][2], *spec)
    return {f"enemy_id_{slot}": full(ids), f"enemy_kill3{slot}": full(states),
            f"enemy_drawn{15 + slot}": series(n, 0, (first, last, 1)),
            f"enemy_offscr_masked_{slot}": [0] * n, f"enemy_y_{slot}": [100] * n,
            f"enemy_x_{slot}": [120] * n, f"enemy_pageloc_{slot}": [0] * n}


def test_a_squashed_goomba_is_a_stomp_defeat():
    n = 200
    events = GAME.generate(blank(n, **enemy(n, 0, GOOMBA, [(0, 99, 0), (100, 130, SQUASHED)], last=130)))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Stomp/Goomba", 100, 100)]
    assert rows(events, "EnemyHit") == []


def test_an_enemy_stomped_off_the_screen_is_a_stomp_defeat():
    n = 200
    events = GAME.generate(blank(n, **enemy(n, 1, LAKITU, [(0, 99, 0), (100, 140, STOMPED_OFF)], last=140)))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Stomp/Lakitu", 100, 100)]


def test_a_koopa_stomped_into_its_shell_is_hit_not_defeated():
    n = 300
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, [(0, 99, 0), (100, 299, SQUASHED)])))
    assert rows(events, "EnemyDefeated") == []
    assert rows(events, "EnemyHit") == [("EnemyHit/GreenKoopa", 100, 100)]


def test_a_shell_that_lands_is_not_a_defeat():
    n = 300
    states = [(0, 99, 0), (100, 119, SQUASHED), (120, 149, SHELL_MOVING), (150, 169, SHELL_AIRBORNE),
              (170, 299, SHELL_MOVING)]
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, states)))
    assert rows(events, "EnemyDefeated") == []
    assert rows(events, "EnemyHit") == [("EnemyHit/GreenKoopa", 100, 100)]


def test_a_stomp_that_stops_a_moving_shell_is_a_hit():
    n = 300
    states = [(0, 99, 0), (100, 119, SQUASHED), (120, 199, SHELL_MOVING), (200, 299, SQUASHED)]
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, states)))
    assert rows(events, "EnemyHit") == [("EnemyHit/GreenKoopa", 100, 100), ("EnemyHit/GreenKoopa", 200, 200)]


def test_a_shell_knocked_off_is_a_defeat():
    n = 300
    states = [(0, 99, 0), (100, 119, SQUASHED), (120, 199, SHELL_MOVING), (200, 240, KNOCKED_OFF)]
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, states, last=240)))
    assert [r[1] for r in rows(events, "EnemyDefeated")] == [200]
    assert rows(events, "EnemyHit") == [("EnemyHit/GreenKoopa", 100, 100)]


def test_a_stomp_that_removes_the_wings_is_a_hit():
    n = 300
    variables = enemy(n, 0, [(0, 99, RED_PARATROOPA), (100, 299, RED_KOOPA_DEMOTED)], 0)
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "EnemyHit") == [("EnemyHit/RedParatroopa", 100, 100)]
    assert rows(events, "EnemyDefeated") == []


def test_a_winged_koopa_knocked_off_is_a_defeat_and_not_a_hit():
    n = 300
    variables = enemy(n, 0, [(0, 99, GREEN_PARATROOPA), (100, 299, GREEN_KOOPA)],
                      [(0, 99, 0), (100, 140, KNOCKED_OFF)], last=140)
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "EnemyHit") == []
    assert [r[1] for r in rows(events, "EnemyDefeated")] == [100]


# ------------------------------------------------------------------ shell kicks

def test_a_kicked_shell_starts_moving():
    n = 300
    states = [(0, 99, 0), (100, 119, SQUASHED), (120, 299, SHELL_MOVING)]
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, states)))
    assert rows(events, "ShellStartedMoving") == [("ShellStartedMoving", 120, 120)]


def test_a_shell_kicked_as_the_koopa_comes_out_starts_moving():
    n = 300
    states = [(0, 99, 0), (100, 199, SQUASHED), (200, 219, 0x03), (220, 299, 0x83)]
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, states)))
    assert rows(events, "ShellStartedMoving") == [("ShellStartedMoving", 220, 220)]


def test_a_shell_that_lands_or_bounces_does_not_start_moving_again():
    n = 300
    states = [(0, 99, 0), (100, 119, SQUASHED), (120, 149, SHELL_MOVING), (150, 169, SHELL_AIRBORNE),
              (170, 299, SHELL_MOVING)]
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, states)))
    assert rows(events, "ShellStartedMoving") == [("ShellStartedMoving", 120, 120)]


def test_a_shell_stopped_and_kicked_again_starts_moving_twice():
    n = 300
    states = [(0, 99, 0), (100, 119, SQUASHED), (120, 199, SHELL_MOVING), (200, 219, SQUASHED),
              (220, 299, SHELL_MOVING)]
    events = GAME.generate(blank(n, **enemy(n, 0, GREEN_KOOPA, states)))
    assert [r[1] for r in rows(events, "ShellStartedMoving")] == [120, 220]


# ------------------------------------------------------------------ causes of a knocked-off defeat

def at(n, slot, x, y):
    """Position of the object of a slot, constant over the repetition."""
    return {f"enemy_x_{slot}": [x] * n, f"enemy_pageloc_{slot}": [0] * n, f"enemy_y_{slot}": [y] * n}


def player(n, x, y, **more):
    v = {"player_x_posHi": [0] * n, "player_x_posLo": [x] * n, "player_y_pos": [y] * n}
    v.update(more)
    return v


def knocked_off(n, slot=0, ident=GOOMBA, x=120, y=100):
    v = enemy(n, slot, ident, [(0, 99, 0), (100, 140, KNOCKED_OFF)], last=140)
    v.update(at(n, slot, x, y))
    return v


def test_an_enemy_touched_with_the_star_is_a_star_defeat():
    n = 200
    events = GAME.generate(blank(n, **knocked_off(n), **player(n, 116, 104, star_timer=series(n, 0, (50, 150, 20)))))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Star/Goomba", 100, 100)]


def test_an_enemy_hit_by_a_sliding_shell_is_a_shell_defeat():
    n = 200
    shell = enemy(n, 1, GREEN_KOOPA, [(0, 49, 0), (50, 69, SQUASHED), (70, 199, SHELL_MOVING)])
    shell.update(at(n, 1, 112, 100))
    score = series(n, 0, (105, n - 1, 50))
    events = GAME.generate(blank(n, **knocked_off(n), **shell, **player(n, 40, 100), score=score))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Shell/Goomba", 100, 100)]


def test_a_goomba_on_a_block_bumped_from_below_is_a_block_bump_defeat():
    n = 200
    events = GAME.generate(blank(n, **knocked_off(n, y=100), **player(n, 122, 124)))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/BlockBump/Goomba", 100, 100)]


def test_an_enemy_knocked_off_at_a_distance_by_fire_mario_is_a_fireball_defeat():
    n = 200
    events = GAME.generate(blank(n, **knocked_off(n), **player(n, 60, 100), player_status=[2] * n))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Fireball/Goomba", 100, 100)]


def test_the_star_takes_the_enemy_it_touches_even_with_fire_mario():
    n = 200
    events = GAME.generate(blank(n, **knocked_off(n), **player(n, 116, 104, star_timer=[20] * n),
                                 player_status=[2] * n))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Star/Goomba", 100, 100)]


def test_a_fireball_beside_a_sliding_shell_is_told_by_the_points():
    n = 200
    shell = enemy(n, 1, GREEN_KOOPA, [(0, 49, 0), (50, 69, SQUASHED), (70, 199, SHELL_MOVING)])
    shell.update(at(n, 1, 112, 100))
    variables = dict(**knocked_off(n), **shell, **player(n, 40, 100), player_status=[2] * n)
    plain = GAME.generate(blank(n, **variables, score=series(n, 0, (105, n - 1, 10))))
    chain = GAME.generate(blank(n, **variables, score=series(n, 0, (105, n - 1, 50))))
    assert rows(plain, "EnemyDefeated") == [("EnemyDefeated/Fireball/Goomba", 100, 100)]
    assert rows(chain, "EnemyDefeated") == [("EnemyDefeated/Shell/Goomba", 100, 100)]


def test_without_the_fire_flower_a_hammer_bro_knocked_off_is_a_block_bump():
    n = 200
    events = GAME.generate(blank(n, **knocked_off(n, ident=0x05, y=100), **player(n, 118, 112)))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/BlockBump/HammerBro", 100, 100)]


def test_an_enemy_on_a_block_the_starred_player_hits_from_below_is_a_block_bump():
    n = 200
    star = series(n, 0, (50, 150, 20))
    rising = [124 + 4 * min(max(100 - f, 0), 10) for f in range(n)]   # 4 px per frame, stopped by the block on frame 100
    bro = knocked_off(n, ident=0x05, y=100)
    events = GAME.generate(blank(n, **bro, **player(n, 118, 124, star_timer=star, player_y_pos=rising)))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/BlockBump/HammerBro", 100, 100)]
    events = GAME.generate(blank(n, **bro, **player(n, 118, 124, star_timer=star)))      # not rising: touched
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Star/HammerBro", 100, 100)]


def test_fire_mario_beside_a_goomba_is_a_fireball_not_a_block_bump():
    n = 200
    events = GAME.generate(blank(n, **knocked_off(n, y=100), **player(n, 96, 110), player_status=[2] * n))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Fireball/Goomba", 100, 100)]


# ------------------------------------------------------------------ bricks

def test_a_brick_is_smashed_when_the_shatter_sound_is_queued():
    n = 200
    events = GAME.generate(blank(n, sfx_register_1=series(n, 0, (80, 80, 0x01)), score=series(n, 0, (80, n - 1, 5))))
    assert rows(events, "BlockSmashed") == [("BlockSmashed", 80, 80)]


def test_a_brick_smashed_with_a_coin_on_top_has_its_row():
    n = 200
    events = GAME.generate(blank(n, sfx_register_1=series(n, 0, (80, 80, 0x01)), score=series(n, 0, (80, n - 1, 25))))
    assert rows(events, "BlockSmashed") == [("BlockSmashed", 80, 80)]


def test_a_score_step_of_fifty_points_without_the_sound_is_not_a_brick():
    n = 200
    events = GAME.generate(blank(n, score=series(n, 0, (80, n - 1, 5)), jump_airborne=[1] * n))
    assert rows(events, "BlockSmashed") == []


def test_a_shatter_sound_held_over_a_repeated_frame_is_one_brick():
    n = 200
    events = GAME.generate(blank(n, sfx_register_1=series(n, 0, (80, 81, 0x01))))
    assert rows(events, "BlockSmashed") == [("BlockSmashed", 80, 80)]


# ------------------------------------------------------------------ one row per object

BUZZY_BEETLE, FLAG = 0x02, 0x30


def test_a_second_enemy_in_the_same_slot_has_its_own_row():
    n = 300
    variables = enemy(n, 0, [(0, 149, GOOMBA), (150, 299, BUZZY_BEETLE)], 0, first=10, last=250)
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "EnemyOnScreen") == [("EnemyOnScreen/Goomba", 10, 149),
                                             ("EnemyOnScreen/BuzzyBeetle", 150, 250)]


def test_a_koopa_that_lost_its_wings_has_its_own_row():
    n = 300
    variables = enemy(n, 0, [(0, 99, RED_PARATROOPA), (100, 299, RED_KOOPA_DEMOTED)], 0, first=10, last=250)
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "EnemyOnScreen") == [("EnemyOnScreen/RedParatroopa", 10, 99),
                                             ("EnemyOnScreen/RedKoopa", 100, 250)]


def test_the_flag_has_its_row_when_it_takes_the_slot_of_an_enemy():
    n = 300
    variables = enemy(n, 0, [(0, 149, GOOMBA), (150, 299, FLAG)], 0, first=10, last=299)
    events = GAME.generate(blank(n, **variables))
    assert [r[:2] for r in rows(events, "SceneryOnScreen/Flagpole")] == [("SceneryOnScreen/Flagpole", 150)]
    assert rows(events, "EnemyOnScreen") == [("EnemyOnScreen/Goomba", 10, 149)]


# ------------------------------------------------------------------ on-screen rows from positions

SPRING, POWERUP, VINE, STAR_FLAG = 0x32, 0x2E, 0x2F, 0x31
ITEM_SLOT = 5


def scrolling(n, slot, x, y=100, bits=0):
    """An object loaded at level position ``x`` while the screen scrolls 1 px per frame from 0:
    it comes into the picture on frame ``x - 247`` and leaves it after frame ``x + 7``."""
    return {"xscrollHi": [0] * n, "xscrollLo": list(range(n)),
            f"enemy_pageloc_{slot}": [x // 256] * n, f"enemy_x_{slot}": [x % 256] * n,
            f"enemy_y_{slot}": [y] * n if isinstance(y, int) else y,
            f"enemy_offscr_masked_{slot}": [bits] * n}


def placed(n, slot, ident, x, first=0, **more):
    v = enemy(n, slot, ident, 0, first=first)
    v.update(scrolling(n, slot, x, **more))
    return v


def test_an_enemy_row_starts_when_the_enemy_comes_into_the_recorded_picture():
    n = 200
    events = GAME.generate(blank(n, **placed(n, 0, GOOMBA, 347)))      # in the 8 cropped columns until frame 99
    assert rows(events, "EnemyOnScreen") == [("EnemyOnScreen/Goomba", 100, 199)]


def test_a_slot_emptied_and_filled_again_within_the_gap_is_two_objects():
    n = 300
    variables = enemy(n, 0, GOOMBA, 0, first=10)
    variables["enemy_drawn15"] = series(n, 1, (0, 9, 0), (150, 151, 0))          # freed for 2 frames
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == [
        ("EnemyOnScreen/Goomba", 10, 149), ("EnemyOnScreen/Goomba", 152, 299)]
    variables = enemy(n, 0, GOOMBA, 0, first=10)
    variables["enemy_offscr_masked_0"] = series(n, 0, (150, 151, 8))            # same object, bits set for 2 frames
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == [("EnemyOnScreen/Goomba", 10, 299)]


def test_two_enemies_one_leaving_where_the_other_comes_in_are_two_rows():
    n = 300
    first, second = enemy(n, 0, GOOMBA, 0, first=10, last=149), enemy(n, 1, GOOMBA, 0, first=150)
    events = GAME.generate(blank(n, **first, **second))
    assert rows(events, "EnemyOnScreen") == [("EnemyOnScreen/Goomba", 10, 149), ("EnemyOnScreen/Goomba", 150, 299)]


PIRANHA_PLANT = 0x0D


def test_the_resting_line_of_a_plant_is_its_own_pipe_s():
    n = 400
    cycle = lambda low: [low - max(min(f % 100 - 10, 89 - f % 100, 24), 0) for f in range(200)]   # out 24 px, twice
    plant = enemy(n, 0, PIRANHA_PLANT, 0, first=0)
    plant["enemy_y_0"] = cycle(120) + cycle(160)                       # second pipe 40 px lower
    plant["enemy_x_0"] = [120] * 200 + [200] * 200
    events = GAME.generate(blank(n, **plant))
    assert [r[1:] for r in rows(events, "EnemyOnScreen")] == [(12, 87), (112, 187), (212, 287), (312, 387)]


def test_a_plant_knocked_off_does_not_move_its_resting_line():
    n = 260
    cycle = [120 - max(min(f % 100 - 10, 89 - f % 100, 24), 0) for f in range(200)]         # out 24 px, twice
    plant = enemy(n, 0, PIRANHA_PLANT, [(0, 219, 0), (220, n - 1, 0x22)], first=0)
    plant["enemy_y_0"] = cycle + [120] * 20 + [120 + 2 * k for k in range(1, 41)]             # then drops off
    events = GAME.generate(blank(n, **plant))
    assert [r[1:] for r in rows(events, "EnemyOnScreen")] == [(12, 87), (112, 187)]


def test_the_flagpole_row_starts_when_the_flag_comes_into_the_picture():
    n = 200
    events = GAME.generate(blank(n, **placed(n, 0, FLAG, 347)))
    assert [r[:2] for r in rows(events, "SceneryOnScreen/Flagpole")] == [("SceneryOnScreen/Flagpole", 108)]


def test_the_castle_row_starts_when_its_left_wall_comes_into_the_picture():
    n = 200
    events = GAME.generate(blank(n, **placed(n, 0, STAR_FLAG, 347)))
    assert [r[:2] for r in rows(events, "SceneryOnScreen/Castle")] == [("SceneryOnScreen/Castle", 68)]


def test_the_large_castle_of_a_third_level_is_wider():
    n = 200
    events = GAME.generate(blank(n, levelLo=[2] * n, **placed(n, 0, STAR_FLAG, 347)))
    assert [r[:2] for r in rows(events, "SceneryOnScreen/Castle")] == [("SceneryOnScreen/Castle", 36)]


def test_a_spring_row_starts_with_the_spring_in_the_picture():
    n = 200
    events = GAME.generate(blank(n, **placed(n, 0, SPRING, 347)))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/JumpspringObject", 100, 199)]


def test_an_enemy_below_the_last_line_of_the_picture_has_no_row():
    n = 200
    variables = enemy(n, 0, GOOMBA, 0)
    variables["enemy_y_0"] = [236] * n
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == []


def test_a_powerup_row_opens_on_the_block_hit_whatever_the_offscreen_bits_hold():
    n = 200
    events = GAME.generate(blank(n, **placed(n, ITEM_SLOT, POWERUP, 300, first=120, bits=8)))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/Powerup", 120, 199)]


def test_a_vine_out_of_a_block_has_its_row_and_keeps_it_past_the_top_of_the_picture():
    n = 200
    climb = [max(80 - k // 2, 0) for k in range(100)] + [255 - k // 2 for k in range(30)] + [240] * 70
    events = GAME.generate(blank(n, **placed(n, ITEM_SLOT, VINE, 150, first=20, y=climb, bits=8)))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/VineObject", 20, 157)]


def test_a_vine_at_the_entrance_of_a_bonus_area_starts_when_its_top_is_in_the_picture():
    n = 200
    rise = [max(240 - k // 2, 144) for k in range(n)]
    events = GAME.generate(blank(n, **placed(n, ITEM_SLOT, VINE, 150, y=rise)))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/VineObject", 18, 157)]


def test_the_entries_a_growing_vine_adds_in_other_slots_give_no_row():
    n = 200
    events = GAME.generate(blank(n, **placed(n, 3, VINE, 150, y=0)))
    assert rows(events, "ItemOnScreen") == []


# ------------------------------------------------------------------ end of the level

FLAGPOLE_SLIDE, END_LEVEL, PIPE_ENTRY = 4, 5, 3


def test_the_level_is_completed_on_the_frame_the_flagpole_is_grabbed():
    n = 300
    engine = series(n, PLAY, (200, 261, FLAGPOLE_SLIDE), (262, n - 1, END_LEVEL))
    events = GAME.generate(blank(n, player_state=engine))
    assert rows(events, "LevelCompleted") == [("LevelCompleted", 200, 200)]
    assert rows(events, "Screen") == [("Screen/Gameplay", 0, 199), ("Screen/LevelEnd", 200, 299)]


def test_the_screen_after_a_warp_exit_is_the_level_end():
    n = 300
    engine = series(n, PLAY, (299, 299, PIPE_ENTRY))
    events = GAME.generate(blank(n, player_state=engine, world=series(n, 1, (299, 299, 4))))
    assert rows(events, "LevelExited") == [("LevelExited/Warp", 299, 299)]
    assert rows(events, "Screen") == [("Screen/Gameplay", 0, 298), ("Screen/LevelEnd", 299, 299)]


def test_a_pipe_inside_the_level_is_a_transition():
    n = 300
    engine = series(n, PLAY, (100, 160, PIPE_ENTRY))
    events = GAME.generate(blank(n, player_state=engine))
    assert rows(events, "Screen") == [("Screen/Gameplay", 0, 99), ("Screen/Transition", 100, 160),
                                      ("Screen/Gameplay", 161, 299)]


# ------------------------------------------------------------------ outcome


def test_outcome_says_how_the_repetition_ended():
    n = 60
    assert GAME.outcome(blank(n, player_state=series(n, PLAY, (40, 59, 5)))) == "cleared"   # end-of-level routine
    assert GAME.outcome(blank(n, world=series(n, 0, (40, 59, 3)))) == "cleared"            # warp zone
    assert GAME.outcome(blank(n, lives=series(n, 2, (59, 59, -1)))) == "failed"            # last life lost
    assert GAME.outcome(blank(n)) == "interrupted"                                         # stops in play


# ------------------------------------------------------------------ summary fields

def summary_of(variables):
    variables.setdefault("xscrollHi", [0] * len(variables["score"]))
    variables.setdefault("xscrollLo", [0] * len(variables["score"]))
    return GAME.summary(variables, GAME.generate(variables))


def test_the_summary_counts_defeats_and_stomps_from_the_rows():
    n = 300
    goomba = enemy(n, 0, GOOMBA, [(0, 99, 0), (100, 130, SQUASHED)], last=130)
    koopa = enemy(n, 1, GREEN_KOOPA, [(0, 149, 0), (150, 199, SQUASHED), (200, 299, SHELL_MOVING)])
    bullet = enemy(n, 2, 0x08, [(0, 219, 0), (220, 250, KNOCKED_OFF)], last=250)
    bullet.update(at(n, 2, 124, 100))
    summary = summary_of(blank(n, **goomba, **koopa, **bullet, **player(n, 120, 104, star_timer=[20] * n)))
    assert summary["EnemiesDefeated"] == 2      # the Goomba and the Bullet Bill
    assert summary["EnemiesStomped"] == 2       # the Goomba and the Koopa sent into its shell


def test_the_summary_counts_coins_past_a_hundred():
    n = 400
    coins = [min(k // 2, 99) for k in range(200)] + [0] * 100 + [1] * 100
    assert summary_of(blank(n, coins=coins))["CoinsCollected"] == 101


def test_the_distance_is_the_farthest_position_reached():
    n = 300
    scroll = list(range(200)) + [50] * 100          # a death sends the player back
    summary = summary_of(blank(n, xscrollLo=scroll, xscrollHi=[0] * n))
    assert summary["DistanceTraveled"] == 199


# ------------------------------------------------------------------ top and bottom of the picture

def test_an_egg_thrown_just_over_the_first_line_keeps_its_row():
    n = 200
    variables = enemy(n, 0, 0x12, 0)
    variables["enemy_y_0"] = [20] * 60 + [8, 3, 255, 252, 251, 251, 251, 253, 0, 4] + [30] * 130
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == [("EnemyOnScreen/Spiny", 10, 199)]


def test_an_enemy_that_drops_out_at_the_bottom_ends_its_row_on_the_last_line():
    n = 200
    variables = enemy(n, 0, GOOMBA, 0)
    variables["enemy_y_0"] = [180] * 100 + [200, 215, 223, 229, 243, 250, 255] + [255] * 93      # drawn 8 lines lower
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == [("EnemyOnScreen/Goomba", 10, 102)]


def test_a_powerup_released_while_another_holds_the_item_slot_has_its_own_row():
    n = 300
    variables = placed(n, ITEM_SLOT, POWERUP, 300, first=20)
    variables["xscrollLo"] = [100] * n
    variables["enemy_kill35"] = series(n, 0, (20, 36, 1), (37, 149, 0x80), (150, 166, 1), (167, n - 1, 0x80))
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/Powerup", 20, 149), ("ItemOnScreen/Powerup", 150, 299)]


def collected(n, at):
    """A power-up released on frame 20 and collected on frame ``at``: the slot is emptied there."""
    variables = placed(n, ITEM_SLOT, POWERUP, 300, first=20)
    variables["xscrollLo"] = [100] * n
    variables["enemy_drawn20"] = series(n, 0, (20, at - 1, 1))
    variables["frame_counter"] = [f % 256 for f in range(n)]
    return variables


def test_a_powerup_row_includes_the_frame_the_item_is_collected():
    n = 300
    events = GAME.generate(blank(n, **collected(n, 150)))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/Powerup", 20, 150)]


def test_a_powerup_row_keeps_the_frames_the_game_skips_after_the_pickup():
    n = 300
    variables = collected(n, 150)
    variables["frame_counter"] = [f % 256 for f in range(151)] + [150] + [(f - 1) % 256 for f in range(152, n)]
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/Powerup", 20, 151)]


def test_a_powerup_removed_outside_normal_play_ends_its_row_on_its_last_frame():
    n = 300
    variables = collected(n, 150)
    variables["player_state"] = series(n, PLAY, (140, 200, 0))          # the area changes: nothing is collected
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/Powerup", 20, 149)]


def test_a_powerup_collected_under_the_last_line_ends_its_row_before_the_pickup():
    n = 300
    variables = collected(n, 150)
    variables["enemy_y_5"] = [100] * 140 + [196 + 3 * k for k in range(10)] + [226] * 150     # 223 on frame 149, then lower
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/Powerup", 20, 149)]
    variables["enemy_y_5"] = [100] * 140 + [196 + 3 * k for k in range(10)] + [223] * 150     # still on its last line
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "ItemOnScreen") == [("ItemOnScreen/Powerup", 20, 150)]


BULLET_FROM_CANNON = 0x33


def test_a_bullet_bill_stomped_early_in_its_flight_keeps_its_row():
    n = 200
    variables = enemy(n, 0, BULLET_FROM_CANNON, [(0, 49, 0), (50, 110, STOMPED_OFF)], last=110)
    variables["enemy_x_0"] = [200 - k for k in range(50)] + [150] * 150      # flies 40 frames, then drops
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "EnemyOnScreen") == [("EnemyOnScreen/BulletBill", 11, 110)]
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/Stomp/BulletBill", 50, 50)]


def test_a_bullet_bill_that_never_leaves_its_cannon_gives_no_row():
    n = 200
    events = GAME.generate(blank(n, **enemy(n, 0, BULLET_FROM_CANNON, 0)))
    assert rows(events, "EnemyOnScreen") == []


def test_a_bullet_bill_frozen_by_a_death_keeps_its_row():
    n = 300
    variables = enemy(n, 0, BULLET_FROM_CANNON, 0)
    variables["enemy_x_0"] = [200 - k for k in range(40)] + [160] * 260       # flies 30 frames, then the game freezes
    events = GAME.generate(blank(n, **variables))
    assert rows(events, "EnemyOnScreen") == [("EnemyOnScreen/BulletBill", 11, 299)]


def test_a_cannon_bullet_row_starts_on_its_first_move():
    n = 200
    variables = enemy(n, 0, BULLET_FROM_CANNON, 0)                             # written into the slot on frame 10
    variables["enemy_x_0"] = [200] * 11 + [200 - k for k in range(1, 190)]     # first move on frame 11
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == [("EnemyOnScreen/BulletBill", 11, 199)]


def test_a_cannon_bullet_held_by_a_freeze_starts_when_it_moves():
    n = 200
    variables = enemy(n, 0, BULLET_FROM_CANNON, 0)
    variables["enemy_x_0"] = [200] * 25 + [200 - k for k in range(1, 176)]     # held in the cannon until frame 24
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == [("EnemyOnScreen/BulletBill", 25, 199)]


def test_a_cannon_bullet_that_comes_into_the_picture_in_flight_keeps_its_start():
    n = 200
    variables = placed(n, 0, BULLET_FROM_CANNON, 347)                          # in the slot from frame 0
    variables["enemy_x_0"] = [(347 - k // 2) % 256 for k in range(n)]
    events = rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen")
    start = events[0][1]
    assert start > 0 and variables["enemy_drawn15"][start - 1] == 1            # not the frame the slot is filled
    variables = placed(n, 0, BULLET_FROM_CANNON, 347, first=start)             # the same flight, written on that frame
    variables["enemy_x_0"] = [(347 - k // 2) % 256 for k in range(n)]
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen")[0][1] > start


def test_a_frenzy_bullet_row_starts_with_the_bullet_in_the_picture():
    n = 200
    variables = enemy(n, 0, 0x08, 0)
    variables["enemy_x_0"] = [200 - k for k in range(n)]
    assert rows(GAME.generate(blank(n, **variables)), "EnemyOnScreen") == [("EnemyOnScreen/BulletBill", 10, 199)]


# ------------------------------------------------------------------ falls

def test_a_fall_is_dated_from_the_frame_the_player_leaves_the_screen():
    n = 500
    engine = series(n, PLAY, (400, 410, LOSE_LIFE))
    events = GAME.generate(blank(n, player_state=engine, player_y_screen=series(n, 1, (150, 400, 2))))
    assert rows(events, "PlayerDied") == [("PlayerDied/Fall", 150, 150)]
    assert rows(events, "Screen") == [("Screen/Gameplay", 0, 149), ("Screen/Death", 150, 410),
                                      ("Screen/Gameplay", 411, 499)]


def test_without_the_height_a_fall_is_dated_from_the_last_tick_of_the_timer():
    n = 500
    engine = series(n, PLAY, (400, 410, LOSE_LIFE))
    # The timer ticks every 24 frames, for the last time on frame 144: the player leaves the
    # screen after it. It restarts with the level, on frame 411.
    ticks = [min(f, 144) // 24 if f <= 410 else (f - 411) // 24 for f in range(n)]
    events = GAME.generate(blank(n, player_state=engine, player_y_screen=[0] * n, **timer(ticks)))
    assert rows(events, "PlayerDied") == [("PlayerDied/Fall", 156, 156)]      # half a tick later


def test_a_death_routine_that_starts_below_the_screen_is_a_fall():
    n = 400
    engine = series(n, PLAY, (200, 299, DEATH), (300, 310, LOSE_LIFE))       # hit by a hammer after the exit
    events = GAME.generate(blank(n, player_state=engine, player_y_screen=series(n, 1, (150, 300, 2))))
    assert rows(events, "PlayerDied") == [("PlayerDied/Fall", 150, 150)]
    assert rows(events, "Screen")[:2] == [("Screen/Gameplay", 0, 149), ("Screen/Death", 150, 310)]


def test_a_recording_that_stops_during_a_fall_has_the_fall():
    n = 300
    variables = blank(n, player_y_screen=series(n, 1, (250, n - 1, 2)))
    events = GAME.generate(variables)
    assert rows(events, "PlayerDied") == [("PlayerDied/Fall", 250, 250)]
    assert rows(events, "Screen") == [("Screen/Gameplay", 0, 249), ("Screen/Death", 250, 299)]
    assert GAME.outcome(variables) == "interrupted"


# ------------------------------------------------------------------ outcome and level events

def test_the_outcome_is_cleared_exactly_when_the_level_has_its_end_event():
    n = 300
    slide = blank(n, player_state=series(n, PLAY, (290, n - 1, FLAGPOLE_SLIDE)))    # stops on the flagpole
    assert rows(GAME.generate(slide), "LevelCompleted") == [("LevelCompleted", 290, 290)]
    assert GAME.outcome(slide) == "cleared"
    axe = blank(n, player_state=series(n, PLAY, (290, n - 1, END_LEVEL)))           # a level without a flagpole
    assert rows(GAME.generate(axe), "LevelCompleted") == [("LevelCompleted", 290, 290)]
    assert GAME.outcome(axe) == "cleared"
    warp = blank(n, world=series(n, 1, (299, 299, 4)))
    assert rows(GAME.generate(warp), "LevelExited") == [("LevelExited/Warp", 299, 299)]
    assert rows(GAME.generate(warp), "LevelCompleted") == []
    assert GAME.outcome(warp) == "cleared"
    stopped = blank(n)
    assert rows(GAME.generate(stopped), "LevelCompleted") + rows(GAME.generate(stopped), "LevelExited") == []
    assert GAME.outcome(stopped) == "interrupted"


def test_the_outcome_is_unknown_without_the_life_counter():
    variables = blank(60)
    del variables["lives"]
    assert GAME.outcome(variables) == "unknown"


# ------------------------------------------------------------------ more causes of a knocked-off defeat

def test_fire_mario_under_the_block_of_a_goomba_is_a_block_bump():
    n = 200
    events = GAME.generate(blank(n, **knocked_off(n, y=100), **player(n, 122, 124), player_status=[2] * n))
    assert rows(events, "EnemyDefeated") == [("EnemyDefeated/BlockBump/Goomba", 100, 100)]


def test_the_points_of_a_shell_count_up_to_eight_frames_after_the_defeat():
    n = 200
    variables = dict(**knocked_off(n), **sliding_shell(n), **player(n, 40, 100), player_status=[2] * n)
    eighth = GAME.generate(blank(n, **variables, score=series(n, 0, (108, n - 1, 50))))
    ninth = GAME.generate(blank(n, **variables, score=series(n, 0, (109, n - 1, 50))))
    assert rows(eighth, "EnemyDefeated") == [("EnemyDefeated/Shell/Goomba", 100, 100)]
    assert rows(ninth, "EnemyDefeated") == [("EnemyDefeated/Fireball/Goomba", 100, 100)]


def timer(ticks):
    """The level timer, 300 minus the ticks counted on each frame."""
    return {"time": [300 - k for k in ticks]}


def sliding_shell(n, slot=1, x=112, y=100):
    v = enemy(n, slot, GREEN_KOOPA, [(0, 49, 0), (50, 69, SQUASHED), (70, n - 1, SHELL_MOVING)])
    v.update(at(n, slot, x, y))
    return v


# ------------------------------------------------------------------ bonus area, items, lives, timer

def test_the_fall_out_of_a_bonus_area_is_a_transition():
    n = 400
    events = GAME.generate(blank(n, player_y_screen=series(n, 1, (100, 229, 2)),
                                 player_state=series(n, PLAY, (230, 260, 0))))
    assert rows(events, "Screen") == [("Screen/Gameplay", 0, 99), ("Screen/Transition", 100, 260),
                                      ("Screen/Gameplay", 261, 399)]
    assert rows(events, "PlayerDied") == []


def test_a_powerup_is_collected_when_the_pickup_sound_is_queued():
    n = 200
    events = GAME.generate(blank(n, sfx_register_2=series(n, 0, (100, 101, 0x20))))    # held over a repeated frame
    assert rows(events, "ItemCollected/Powerup") == [("ItemCollected/Powerup", 100, 100)]


def test_a_1up_mushroom_is_a_life_gained():
    n = 300
    events = GAME.generate(blank(n, lives=series(n, 2, (150, n - 1, 3))))
    assert rows(events, "LifeGained") == [("LifeGained", 150, 150)]


def test_a_1up_has_a_pickup_and_a_counter_event():
    n = 200
    events = GAME.generate(blank(n, sfx_register_2=series(n, 0, (100, 100, 0x20)), powerup_type=[3] * n,
                                 lives=series(n, 2, (105, n - 1, 3))))
    assert rows(events, "ItemCollected") == [("ItemCollected/1Up", 100, 100)]
    assert rows(events, "LifeGained") == [("LifeGained", 105, 105)]


def test_the_timer_warning_is_the_hurry_up_music():
    n = 200
    events = GAME.generate(blank(n, event_music_queue=series(n, 0, (100, 103, 0x40))))
    assert rows(events, "TimerWarningStarted") == [("TimerWarningStarted", 100, 100)]


def test_stationary_plant_at_pipe_exit_stays_hidden():
    events = GAME.generate(blank(100, **placed(100, 0, 0x0D, 100, y=176)))
    assert not rows(events, "EnemyOnScreen/PiranhaPlant")


def test_fireworks_are_not_items():
    events = GAME.generate(blank(100, **placed(100, 0, 0x16, 100)))
    assert not rows(events, "ItemOnScreen")


def test_scenery_family_has_a_machine_readable_landmark_qualifier():
    from videogames_utils.events.vocabulary import event_types
    families = event_types(GAME.vocabulary, families=GAME.families)
    assert set(families["SceneryOnScreen"]["landmark"]) == {"Castle", "Flagpole"}


def test_moving_plant_can_emerge_from_a_resting_line():
    n = 90
    y = series(n, 176, (20, 49, 152))
    events = GAME.generate(blank(n, **placed(n, 0, 0x0D, 100, y=y)))
    assert rows(events, "EnemyOnScreen/PiranhaPlant") == [("EnemyOnScreen/PiranhaPlant", 20, 49)]


def test_items_on_screen_and_collectible_subtypes():
    n = 200
    for kind, label in enumerate(("Mushroom", "FireFlower", "Star", "1Up")):
        obj = placed(n, ITEM_SLOT, POWERUP, 100, first=20)
        events = GAME.generate(blank(n, **obj, powerup_type=[kind] * n,
                                     sfx_register_2=series(n, 0, (120, 120, 0x20))))
        assert rows(events, "ItemCollected") == [(f"ItemCollected/{label}", 120, 120)]
        assert rows(events, "ItemOnScreen")[0][0] == f"ItemOnScreen/{label}"


def test_1up_with_masked_sound_requires_disappearance_and_delayed_life():
    n = 200
    obj = placed(n, ITEM_SLOT, POWERUP, 100, first=20)
    obj["enemy_drawn20"] = series(n, 0, (20, 119, 1))
    v = blank(n, **obj, powerup_type=[3] * n, sfx_register_2=series(n, 0, (120, 120, 8)))
    assert not rows(GAME.generate(v), "ItemCollected/1Up")
    v["lives"] = series(n, 2, (125, n - 1, 3))
    assert rows(GAME.generate(v), "ItemCollected/1Up") == [("ItemCollected/1Up", 120, 120)]
    v["sfx_register_2"][120] = 0x20
    assert rows(GAME.generate(v), "ItemCollected/1Up") == [("ItemCollected/1Up", 120, 120)]


def _hit_replay(engine):
    n = 300
    v = blank(n)
    v["player_state"] = series(n, PLAY, (100, 199, engine), (200, 210, LOSE_LIFE))
    for c in GAME.ram_candidates:
        if c.name.startswith("hit_"):
            v[c.name] = [0] * n
    for i in range(3):
        v[f"hit_box_{2*i}"] = [0x2020] * n
        v[f"hit_box_{2*i+1}"] = [0x2828] * n
    return v


def test_stomp_defeat_leaves_the_other_contact_regardless_of_species():
    for victim, state, other, source in [
        (8, 32, 6, "Goomba"), (8, 32, 0, "GreenKoopa"),
        (6, 4, 8, "BulletBill"), (5, 32, 6, "Goomba"),
        (0, 4, 8, "BulletBill"), (6, 34, 8, "Unknown"),
    ]:
        v = _hit_replay(11)
        for i, code in enumerate([victim, other]):
            v[f"enemy_drawn{15 + i}"] = [1] * 300
            v[f"enemy_id_{i}"] = [code] * 300
            v[f"hit_enemy_{i}"] = series(300, 0, (100, 101, 1))
        assert rows(GAME.generate(v), "PlayerDied") == [("PlayerDied/Enemy/Unknown", 100, 100)]
        v["enemy_kill30"] = series(300, 0, (100, 101, state))
        assert rows(GAME.generate(v), "PlayerDied") == [("PlayerDied/Enemy/" + source, 100, 100)]
        if source == "Unknown":
            continue
        v["hit_enemy_1"] = [0] * 300
        assert rows(GAME.generate(v), "PlayerDied") == [("PlayerDied/Enemy/Unknown", 100, 100)]


def test_thrown_hammer_requires_contact_and_recent_overlap():
    v = _hit_replay(10)
    v["hit_misc_state_0"] = [129] * 300
    v["hit_misc_0"][100] = 1
    assert rows(GAME.generate(v), "PlayerDamaged") == [("PlayerDamaged/Unknown", 100, 100)]
    v["hit_box_18"][99], v["hit_box_19"][99] = 0x2424, 0x2929
    assert rows(GAME.generate(v), "PlayerDamaged") == [("PlayerDamaged/Hammer", 100, 100)]
    v["hit_misc_0"][99] = 1
    assert rows(GAME.generate(v), "PlayerDamaged") == [("PlayerDamaged/Unknown", 100, 100)]


def _contacts(engine, *codes):
    v = _hit_replay(engine)
    for i, code in enumerate(codes):
        v[f"enemy_drawn{15 + i}"] = [1] * 300
        v[f"enemy_id_{i}"] = [code] * 300
        v[f"hit_enemy_{i}"][100] = 1
    return v


def test_simultaneous_stomp_of_a_survivor_excludes_only_its_slot():
    for engine, label in [(10, "PlayerDamaged"), (11, "PlayerDied/Enemy")]:
        for before, after, state, new_state in [
            (0, 0, 0, 4), (2, 2, 0, 4), (3, 3, 132, 4),
            (14, 0, 0, 0), (15, 1, 0, 0), (16, 0, 0, 0),
        ]:
            v = _contacts(engine, before, 6)
            v["enemy_id_0"] = series(300, before, (100, 299, after))
            v["enemy_kill30"] = series(300, state, (100, 299, new_state))
            events = GAME.generate(v)
            assert len(rows(events, "EnemyHit")) == 1
            assert rows(events, label) == [(label + "/Goomba", 100, 100)]
            v["hit_enemy_1"][100] = 0
            assert rows(GAME.generate(v), label) == [(label + "/Unknown", 100, 100)]


def test_old_shell_state_is_not_a_new_stomp():
    v = _contacts(11, 0, 6)
    v["enemy_kill30"] = [4] * 300
    assert rows(GAME.generate(v), "PlayerDied") == [("PlayerDied/Enemy/Unknown", 100, 100)]


def test_same_type_contacts_require_consistent_evidence():
    for first, second, name in [(6, 6, "Goomba"), (8, 51, "BulletBill"), (6, 5, "Unknown")]:
        v = _contacts(10, first, second)
        assert rows(GAME.generate(v), "PlayerDamaged") == [("PlayerDamaged/" + name, 100, 100)]
        v["hit_box_4"][100] = 0
        v["hit_box_5"][100] = 0
        assert rows(GAME.generate(v), "PlayerDamaged") == [("PlayerDamaged/Unknown", 100, 100)]


def test_stomp_and_thrown_hammer():
    v = _contacts(10, 6)
    v["enemy_kill30"] = series(300, 0, (100, 110, 4))
    v["hit_misc_state_0"][100] = 129
    v["hit_misc_0"][100] = 1
    v["hit_box_18"][100], v["hit_box_19"][100] = 0x2424, 0x2929
    assert rows(GAME.generate(v), "PlayerDamaged") == [("PlayerDamaged/Hammer", 100, 100)]


def test_castle_contacts_and_non_damaging_slots():
    for code, name in [(12, "Podoboo"), (21, "BowserFlame"), (45, "Bowser"),
                       (27, "Unknown"), (31, "Unknown"), (36, "Unknown"),
                       (46, "Unknown"), (255, "Unknown")]:
        v = _contacts(11, code)
        assert rows(GAME.generate(v), "PlayerDied") == [("PlayerDied/Enemy/" + name, 100, 100)]
        v["hit_enemy_0"][100] = 0
        assert rows(GAME.generate(v), "PlayerDied") == [("PlayerDied/Enemy/Unknown", 100, 100)]


def test_bullet_contact_when_other_slot_loses_wings():
    v = _contacts(11, 51, 14)
    v["enemy_id_1"] = series(300, 14, (100, 299, 0))
    events = GAME.generate(v)
    assert rows(events, "EnemyHit") == [("EnemyHit/GreenParatroopaJump", 100, 100)]
    assert rows(events, "PlayerDied") == [("PlayerDied/Enemy/BulletBill", 100, 100)]


def test_partial_plant_cycle_uses_the_lower_stop_even_when_cleared_at_despawn():
    n = 90
    y = [176] * 25 + [175, 174] + [159] * 63
    v = placed(n, 1, 0x0D, 100, y=y)
    events = GAME.generate(blank(n, **v, piranha_rest_y_1=[176] * (n - 1) + [0]))
    assert rows(events, "EnemyOnScreen/PiranhaPlant") == [("EnemyOnScreen/PiranhaPlant", 26, 89)]


def test_a_stationary_plant_above_its_own_stop_is_visible():
    n = 90
    v = placed(n, 0, 0x0D, 100, y=160)
    events = GAME.generate(blank(n, **v, piranha_rest_y_0=[176] * n))
    assert rows(events, "EnemyOnScreen/PiranhaPlant") == [("EnemyOnScreen/PiranhaPlant", 0, 89)]


def test_missing_or_unreliable_plant_stop_preserves_partial_cycle_estimate():
    n = 90
    v = placed(n, 0, 0x0D, 100, y=[176] * 30 + [159] * 60)
    for stop in (None, [0] * n, [192] * n, [176] * 45 + [160] * 45):
        extra = {} if stop is None else {"piranha_rest_y_0": stop}
        events = GAME.generate(blank(n, **v, **extra))
        assert rows(events, "EnemyOnScreen/PiranhaPlant") == [("EnemyOnScreen/PiranhaPlant", 0, 89)]


def _star_and_shot(shot=0, ident=GOOMBA):
    n = 200
    v = blank(n, **knocked_off(n, ident=ident), **player(n, 116, 104, star_timer=[20] * n),
              player_status=[2] * n)
    v[f"fireball_state_{shot}"] = series(n, 1, (100, 103, 0x80))
    # Player, enemy slots (including the item slot), then the two fireballs.
    index = ITEM_SLOT + 2 + shot
    v["hit_box_2"], v["hit_box_3"] = [0x6478] * n, [0x7084] * n
    v[f"hit_box_{2 * index}"], v[f"hit_box_{2 * index + 1}"] = [0x6677] * n, [0x6A7B] * n
    return v


def test_direct_fireball_impact_precedes_star_proximity_for_either_shot():
    for shot, ident, species in ((0, GOOMBA, "Goomba"), (1, GREEN_KOOPA, "GreenKoopa")):
        events = GAME.generate(_star_and_shot(shot, ident))
        assert rows(events, "EnemyDefeated") == [(f"EnemyDefeated/Fireball/{species}", 100, 100)]


def test_old_explosion_or_missing_collision_data_preserves_star():
    for change in ("old", "missing_box", "missing_state", "miss"):
        v = _star_and_shot()
        if change == "old":
            v["fireball_state_0"][99] = 0x80
        elif change == "missing_box":
            del v["hit_box_3"]
        elif change == "missing_state":
            del v["fireball_state_0"]
        else:
            v["hit_box_2"], v["hit_box_3"] = [0x647C] * 200, [0x7088] * 200
        assert rows(GAME.generate(v), "EnemyDefeated") == [("EnemyDefeated/Star/Goomba", 100, 100)]


def test_simultaneous_defeats_require_a_unique_fireball_target():
    v = _star_and_shot()
    v.update(knocked_off(200, slot=1, x=128))
    v["hit_box_4"], v["hit_box_5"] = [0x6480] * 200, [0x708C] * 200
    star = ("EnemyDefeated/Star/Goomba", 100, 100)
    assert sorted(rows(GAME.generate(v), "EnemyDefeated")) == [("EnemyDefeated/Fireball/Goomba", 100, 100), star]
    v["hit_box_4"] = [0x647A] * 200
    assert rows(GAME.generate(v), "EnemyDefeated") == [star, star]
