"""Event generator for Super Mario Bros. on the NES (``SuperMarioBros-Nes``).

The mariostars dataset has a twin of this generator for the Super Mario All-Stars remake.
The two games share the object id table (the SMAS ``sprite_number_*`` values are the SMB1
ids) and the engine states, and the two generators share their structure and most of
their rules. They differ in the variables that carry each signal (:class:`Port`) and in
the rules that depend on the variables each generator reads. Here: the sound queues
(bricks, power-up pickups, timer warning), the off-screen bits of the enemies and the
frame counter. There: the vertical page of the objects, the coin tally of the savestates
and the injury timer of a pipe entry.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from videogames_utils.events import screens, tracking
from videogames_utils.events.emit import EventAccumulator
from videogames_utils.events.spans import clip, constant_runs, nonzero_runs

from . import ram
from .contacts import fireball_hit, hit_label

#: Enemy_State / sprite_state values an enemy takes when the player acts on it.
#: 0x04: stomped and staying where it is: a squashed Goomba, or a Koopa or Buzzy Beetle
#: withdrawn into its shell. 0x20 (EnemyStompedPts): stomped and dropping off the screen
#: (Bullet Bill, Lakitu, flying Cheep Cheep, Hammer Bro). 0x22: knocked off the screen by
#: anything else (star, shell, fireball, block bumped from below). 0x84 is a kicked shell
#: sliding and 0xC4 the same shell in the air: neither is a defeat.
STATE_SQUASHED = 0x04
STATE_STOMPED_OFF = 0x20
STATE_KNOCKED_OFF = 0x22
OFF_STATES = (STATE_STOMPED_OFF, STATE_KNOCKED_OFF)
#: The enemies a stomp sends into their shell instead of removing them: Green Koopa, the
#: Red Koopa a Red Paratroopa becomes, Buzzy Beetle, Red Koopa.
SHELL_IDS = frozenset({0x00, 0x01, 0x02, 0x03})
#: The enemies a block bumped from below knocks off; the others are stunned or turned.
BUMPED_OFF_IDS = frozenset({0x05, 0x06})
#: Bit 7 of the state: a shell that was kicked and is sliding or in the air.
STATE_KICKED_BIT = 0x80
#: Contact distances, in pixels, between the positions of two objects (each is the top
#: left corner of its sprite). Measured on every knocked-off defeat of the mario dataset.
#: A sliding shell and the enemy it hits: at most 24 px apart, 28 px in height.
SHELL_REACH = (24, 28)
#: A close enemy can still be hit by a fireball before Mario reaches it.
#: Use this proximity estimate only after testing for a matching explosion.
STAR_REACH = (20, 36)
#: An enemy standing on the block the player bumps: within 32 px of the player's column
#: and 16 to 64 px above the player's position (24 px for Small Mario, 37 px for Big
#: Mario on a brick; a Hammer Bro in mid-jump can be anywhere in the band).
BUMP_REACH = (32, 16, 64)
#: Points of the first enemy a sliding shell knocks off; each further one gives more.
#: Every other way of knocking an enemy off gives 100 (Goomba), 200 or 1,000 (Hammer Bro).
SHELL_CHAIN_POINTS = 500
HAMMER_BRO_ID, HAMMER_BRO_POINTS = 0x05, 1000
#: The points appear with the floating number, 5 frames after the defeat (0 to 8).
POINTS_DELAY = 8
#: A shell at rest -> the same shell once kicked: from inside its shell (0x04), or while
#: the enemy is coming back out of it (0x03).
KICKS = {0x04: 0x84, 0x03: 0x83}
#: Object id of a winged Koopa -> the id it takes when a stomp removes its wings.
WING_CLIPS = {0x0E: 0x00, 0x10: 0x00, 0x0F: 0x01}

#: PlayerStatus values and the PlayerState form row each gets.
FORM_NAMES = {0: "Small", 1: "Super", 2: "Fire"}

#: GameEngineSubroutine ($000E) values, from SMBDIS.ASM's dispatch table. This is the
#: game's own statement of what the player is doing, so it is preferred over inferring
#: events from counters that only move after an animation finishes.
#:
#: Super Mario All-Stars uses the same enumeration in `player_action_state` ($7E000F).
ENGINE_ENTRANCE_TIMER = 0
ENGINE_VINE_AUTOCLIMB = 1
ENGINE_SIDE_PIPE_ENTRY = 2
ENGINE_VERTICAL_PIPE_ENTRY = 3
ENGINE_FLAGPOLE_SLIDE = 4
ENGINE_END_LEVEL = 5
ENGINE_LOSE_LIFE = 6
ENGINE_ENTRANCE = 7
ENGINE_NORMAL_PLAY = 8
ENGINE_CHANGE_SIZE = 9
ENGINE_INJURY_BLINK = 10
ENGINE_DEATH = 11
ENGINE_FIRE_FLOWER = 12

#: Entering a pipe (either orientation).
PIPE_STATES = (ENGINE_SIDE_PIPE_ENTRY, ENGINE_VERTICAL_PIPE_ENTRY)

#: Engine states during which the game, not the player, moves things along: the area
#: entrance timer and black loading screen (0), the automatic vine climb (1), pipe entry
#: (2, 3) and the walk / drop into a new area (7). Verified on rendered frames: 0 is the
#: black screen (the "WORLD x-y" title card at a level start or after a life loss, ~24
#: frames of black between areas otherwise), 2 is Mario sinking into the pipe, 7 is Mario
#: emerging from it.
TRANSITION_STATES = (ENGINE_ENTRANCE_TIMER, ENGINE_VINE_AUTOCLIMB, ENGINE_SIDE_PIPE_ENTRY,
                     ENGINE_VERTICAL_PIPE_ENTRY, ENGINE_ENTRANCE)

#: The flagpole slide and the walk into the castle with the time bonus and fireworks.
LEVEL_END_STATES = (ENGINE_FLAGPOLE_SLIDE, ENGINE_END_LEVEL)

#: Frames from the title card that follows the "TIME UP" screen to the first frame of play.
TIME_UP_CARD_FRAMES = 165

#: EventMusicQueue bit of the "hurry up" music.
MUSIC_TIME_RUNNING_OUT = 0x40

#: The rate at which the game was displayed until May 2022, when the task paced the
#: emulator on the screen's 60 Hz refresh. Sessions from 2022-05-18 on were displayed at the
#: native rate, 60.0998 Hz (videogames_utils#7).
FRAME_RATE = 60.0


@dataclass
class Port:
    """Which RAM variables carry each signal. The mariostars twin has the same class with
    the variables of the SNES game."""

    task: str
    n_slots: int
    #: variable name templates, formatted with the slot index
    type_var: str
    state_var: str
    #: Enemy_Flag, formatted with the number in the variable's name (:func:`_flag_name`)
    flag_var: str
    #: per-slot EnemyOffscrBitsMasked: 0 while the enemy is between the left and right
    #: edges of the console picture
    offscreen_var: str
    #: per-slot position: page and X within the page
    page_var: str
    x_var: str
    #: per-slot Y within the vertical page; the page itself is not read (:func:`_in_lines`)
    enemy_y_var: str
    #: left edge of the screen in the level: page and X within the page
    screen_page_var: str
    screen_x_var: str
    #: number of the level within its world, from 0
    level_var: str
    #: EventMusicQueue, where the game queues the "hurry up" music
    music_var: str
    #: Player_Y_HighPos: 1 while the player is on screen, more once below it. It dates a
    #: fall exactly; a variables file without it falls back on the stopped timer.
    player_y_high_var: str
    #: Square2SoundQueue ($FE), where the pickup routine (HandlePowerUpCollision) queues
    #: Sfx_PowerUpGrab on the frame a power-up is collected.
    pickup_sound_var: str
    #: NoiseSoundQueue ($FD), where the game queues Sfx_BrickShatter (bit 0x01) on the
    #: frame a brick breaks.
    brick_sound_var: str
    #: FrameCounter ($09), which the game increments on every frame it runs. It stands still
    #: on a frame the game skips (its routines overran the previous frame) and during a
    #: pause: the picture of such a frame is the picture of the frame before.
    frame_counter_var: str
    #: scalar signals
    powerup_var: str = "player_status"
    #: PowerUpType ($0039): 0 mushroom, 1 fire flower, 2 star, 3 1-up mushroom.
    powerup_type_var: str = "powerup_type"
    star_timer_var: str = "star_timer"
    injury_timer_var: str = "injury_timer"
    coins_var: str = "coins"
    lives_var: str = "lives"
    timer_var: str = "time"
    engine_var: str = "player_state"
    #: Points per unit of the score variable: the score field is BCD in units of 10
    #: points, so a 500-point defeat reads as 50.
    score_unit: int = 10
    #: The player's position: page and X within the page, and Y within the vertical page.
    player_page_var: str = "player_x_posHi"
    player_x_var: str = "player_x_posLo"
    player_y_var: str = "player_y_pos"


NES = Port(
    task="mario", n_slots=6,
    type_var="enemy_id_{}", state_var="enemy_kill3{}", flag_var="enemy_drawn{}",
    offscreen_var="enemy_offscr_masked_{}",
    page_var="enemy_pageloc_{}", x_var="enemy_x_{}",
    screen_page_var="xscrollHi", screen_x_var="xscrollLo", level_var="levelLo",
    music_var="event_music_queue",
    player_y_high_var="player_y_screen", enemy_y_var="enemy_y_{}",
    pickup_sound_var="sfx_register_2", brick_sound_var="sfx_register_1",
    frame_counter_var="frame_counter",
)

PORT = NES


def _flag_name(port: Port, slot: int) -> str:
    """The Enemy_Flag variables of the six slots are named enemy_drawn15 to
    enemy_drawn20."""
    return port.flag_var.format(15 + slot)


#: The recording shows columns 8 to 247 and lines 8 to 231 of the console's 256 x 240
#: picture. An object is 16 px wide and high and its position is its top left corner.
PICTURE_LEFT, PICTURE_RIGHT, PICTURE_TOP, PICTURE_BOTTOM = 8, 248, 8, 232
OBJECT_WIDTH = OBJECT_HEIGHT = 16
#: An object is drawn 8 lines under its position: a Goomba walking on the ground (line
#: 208) has position 184 and takes lines 192 to 207.
SPRITE_DROP = 8
#: An object last seen above this line that reads a position past the last line has gone
#: over the top of the picture, where the 8-bit position wraps around, not under it.
UPPER_PART = 120

FLAG_ID, STAR_FLAG_ID, VINE_ID = 0x30, 0x31, 0x2F
#: The first pixels of the flag are on the picture 8 px after its position enters the
#: recorded columns: at positions 240 to 247 the picture shows background only (482 of
#: 500 frames), from 239 the flag (240 of 240).
FLAG_BASE = 8
#: The star flag object stands on the castle's door column: the left wall of the castle
#: is 32 px to its left, 64 px for the large castle that ends the third level of a world
#: (read on the picture, 8 levels).
CASTLE_WALL = 32
LARGE_CASTLE_WALL = 64
LARGE_CASTLE_LEVEL = 2


class _Vars:
    """Per-slot and scalar accessors over one repetition's variables dict."""

    def __init__(self, repvars: dict, port: Port):
        self.v = repvars
        self.port = port
        self.n = len(repvars[port.coins_var])
        self.types = self._per_slot(port.type_var)
        self.states = self._per_slot(port.state_var)
        self.flags = [repvars.get(_flag_name(port, i), [0] * self.n)
                      for i in range(port.n_slots)]
        self.offscreen = self._per_slot(port.offscreen_var)
        self.eys = self._per_slot(port.enemy_y_var)
        self.pages = self._per_slot(port.page_var)
        self.xs = self._per_slot(port.x_var)
        self.emerged = _piranha_emerged(self)
        self.screen = self.vine_out = None
        if port.screen_page_var in repvars and port.screen_x_var in repvars:
            self.screen = [page * 256 + x for page, x in
                           zip(repvars[port.screen_page_var], repvars[port.screen_x_var])]
            self.vine_out = _vine_out(self)
        self.in_lines = _in_lines(self)
        level = repvars.get(port.level_var)
        self.castle_wall = (LARGE_CASTLE_WALL if level is not None and len(level)
                            and level[0] == LARGE_CASTLE_LEVEL else CASTLE_WALL)

    def _per_slot(self, pattern: str) -> List[List]:
        """One series per slot; zeros for a variable the repetition does not have."""
        return [self.v.get(pattern.format(i), [0] * self.n) for i in range(self.port.n_slots)]

    def scalar(self, name: str) -> List:
        return self.v.get(name, [0] * self.n)

    def timer(self) -> Optional[List[int]]:
        """The level timer in the game's own units (400 at the start of most levels),
        one value per frame; None if the repetition's variables do not have it."""
        return self.v.get(self.port.timer_var)

    def visible(self, slot: int, frame: int) -> bool:
        """Is this slot showing an object the player can see?

        Enemies: the slot is active (Enemy_Flag), not marked offscreen
        (EnemyOffscrBitsMasked == 0, which follows the left and right edges) and between
        the first and last lines of the picture (:func:`_in_lines`). Items and scenery:
        the slot is active and the object's position is inside the picture
        (:meth:`in_picture`); the game does not keep the offscreen bits of these objects
        up to date.
        """
        if not self.emerged[slot][frame]:
            return False          # a Piranha Plant withdrawn into its pipe
        if not self.flags[slot][frame]:
            return False
        if self.types[slot][frame] in ram.SMB1_ITEM_SCENERY_IDS:
            return self.screen is None or self.in_picture(slot, frame)
        if self.screen is not None:
            # The recording leaves out 8 columns on each side of the console picture, which
            # the game's bits count as on screen: an enemy waits there, at the right edge,
            # before the screen scrolls to it.
            x = self.position(slot, frame) - self.screen[frame]
            if not PICTURE_LEFT - OBJECT_WIDTH < x < PICTURE_RIGHT:
                return False
        return self.offscreen[slot][frame] == 0 and self.in_lines[slot][frame]

    def in_picture(self, slot: int, frame: int) -> bool:
        """Is the item or scenery object of this slot inside the recorded picture?

        Horizontally: part of the object is between the picture's edges; for the star
        flag, part of the castle it stands on. Vertically: :func:`_in_lines`; a vine, whose
        position is its top, from the frame its top comes into the picture on
        (:func:`_vine_out`). Only the item slot's vine has a position: the entries the
        game adds in other slots as the vine grows are not objects.
        """
        kind = self.types[slot][frame]
        x = self.position(slot, frame) - self.screen[frame]
        reach = (self.castle_wall if kind == STAR_FLAG_ID
                 else -FLAG_BASE if kind == FLAG_ID else 0)
        if not (PICTURE_LEFT - OBJECT_WIDTH < x and x - reach < PICTURE_RIGHT):
            return False
        if kind == VINE_ID:
            return slot == self.port.n_slots - 1 and self.vine_out[frame]
        return self.in_lines[slot][frame]

    def position(self, slot: int, frame: int) -> int:
        """X of the object in the level."""
        return self.pages[slot][frame] * 256 + self.xs[slot][frame]

    def player_position(self, frame: int) -> Optional[tuple]:
        """(x in the level, y) of the player, or None if the repetition's variables do not
        have it."""
        port = self.port
        if any(name not in self.v for name in
               (port.player_page_var, port.player_x_var, port.player_y_var)):
            return None
        return (self.v[port.player_page_var][frame] * 256 + self.v[port.player_x_var][frame],
                self.v[port.player_y_var][frame])


#: Plants move through 24 px. The 20 px minimum applies only to the
#: estimate from observed travel when the lower stop is unavailable.
PIRANHA_TRAVEL = 24
PIRANHA_MIN_OBSERVED = 20


def _piranha_emerged(d: "_Vars") -> List[List[bool]]:
    """Hide a plant until its tip rises at least two pixels above its lower stop.

    The game can keep a plant retracted while Mario exits its pipe. A partial
    cycle can end before the plant rises 20 px or returns to the bottom.
    """
    mask = [[True] * d.n for _ in range(d.port.n_slots)]
    for slot in range(d.port.n_slots):
        types, flags, ys = d.types[slot], d.flags[slot], d.eys[slot]
        frame = 0
        while frame < d.n:
            if not flags[frame] or types[frame] != ram.SMB1_PIRANHA_ID:
                frame += 1
                continue
            stop = frame
            # A slot can pass from the plant of one pipe to the plant of another without
            # being freed: a run is one plant, at one place.
            place = d.position(slot, frame)
            while (stop < d.n and flags[stop]
                   and types[stop] == ram.SMB1_PIRANHA_ID
                   and d.position(slot, stop) == place):
                stop += 1
            # Ignore the falling body and any cleared stop byte at despawn.
            live = [k for k in range(frame, stop) if d.states[slot][k] not in OFF_STATES]
            run = [ys[k] for k in live] or ys[frame:stop]
            low, high = min(run), max(run)
            rest = d.v.get(f"piranha_rest_y_{slot}")
            stops = {rest[k] for k in live if rest[k]} if rest is not None else set()
            down = next(iter(stops)) if len(stops) == 1 else None
            if down is None or down % 16 or not high <= down <= low + PIRANHA_TRAVEL:
                # Legacy variables or inconsistent data. Only infer the bottom
                # from a nearly full cycle or a known stationary pipe exit.
                stationary = low == high and high in (96, 112, 128, 144, 160, 176)
                down = high if stationary or high - low >= PIRANHA_MIN_OBSERVED else None
            if down is not None:
                for k in range(frame, stop):
                    mask[slot][k] = ys[k] < down - 1
            frame = stop
    return mask


def _in_lines(d: "_Vars") -> List[List[bool]]:
    """Per slot and frame: is part of the object between the first and last lines of the
    picture?

    The position is 8 bits wide and its vertical page is not read, so a value past
    the last line (224 to 255: the object is drawn `SPRITE_DROP` lines under it) is an
    object under the picture or one that has gone over the top, where the position wraps
    around: a Spiny egg thrown by Lakitu reads 251 to 255 for 18 frames while its lower
    lines stay in view. The two are told apart by where the object was last seen: over
    the top if that was in the upper part of the picture. Over the top, part of the
    object is in view while its position is above 240.
    """
    out = []
    for slot in range(d.port.n_slots):
        ys, flags, types = d.eys[slot], d.flags[slot], d.types[slot]
        mask, seen = [False] * d.n, None
        for frame in range(d.n):
            if not flags[frame] or (frame and types[frame] != types[frame - 1]):
                seen = None
            if not flags[frame]:
                continue
            y = ys[frame] + SPRITE_DROP
            if y < PICTURE_BOTTOM:
                seen, mask[frame] = y, True
            else:
                mask[frame] = (seen is not None and seen < UPPER_PART
                               and y - 256 + OBJECT_HEIGHT > PICTURE_TOP)
        out.append(mask)
    return out


def _vine_out(d: "_Vars") -> List[bool]:
    """Per frame: has the vine of the item slot come out into the picture?

    A vine's position is its top. Out of a block it starts inside the picture and climbs
    past the top line, where its position wraps around while the vine stays in view. At
    the entrance of a bonus area it starts below the last line and rises into the
    picture. So a vine is out from the first frame its top is above the last line (its
    first line is on the picture 2 frames later: 3 of 3 looked at, 0.5 px a frame).
    """
    slot = d.port.n_slots - 1
    out = [False] * d.n
    risen = False
    for frame in range(d.n):
        if not d.flags[slot][frame] or d.types[slot][frame] != VINE_ID:
            risen = False
            continue
        risen = risen or d.eys[slot][frame] < PICTURE_BOTTOM
        out[frame] = risen
    return out


def _is_flying_bullet(d: "_Vars", track) -> bool:
    """True if a Bullet Bill track is a bullet that left its cannon.

    A bullet is created inside the cannon, drawn behind it, and moves in X on every frame
    on which the objects move. A bullet created while they are held never comes out: its
    track does not move at all and gets no row. The objects are held by the freeze of a
    death by an enemy (a bullet created 1 or 2 frames before it: 8 tracks in mario, 1 in
    mariostars) and, in mariostars only, while the player is below the screen in a fall,
    when the cannons go on firing (14 tracks). The test also drops a bullet in flight
    that comes into the picture on the last frame on which it moves (2 tracks in
    mariostars, one column of the bullet inside the picture). A bullet that came out and
    was then frozen, or stomped (it drops straight down), is on screen like any other
    enemy: one step in X before its defeat is enough.
    """
    states = d.states[track.slot]
    xs = [d.position(track.slot, f)
          for f in range(track.frame_start, track.frame_stop + 1)
          if states[f] not in OFF_STATES]
    return len(xs) < 2 or any(a != b for a, b in zip(xs, xs[1:]))


#: Object id of a Bullet Bill fired by a cannon (0x08 is one of a frenzy, which flies in
#: from the edge of the screen).
BULLET_FROM_CANNON = 0x33


def _bullet_start(d: "_Vars", track) -> int:
    """First frame of the row of a Bullet Bill.

    A cannon writes its bullet into a free slot, at the cannon. On that frame the game
    has already drawn the objects, so the bullet has no sprite yet; its first sprites
    are drawn on the frame of its first move, which is the next frame, or a later one
    when the game holds the objects (the fade-in of a level: 15 frames after the slot
    is filled). A row that would start on the frame the slot is filled starts on the
    first move instead.

    Measured on the replays (the frame is drawn twice, with and without the sprites of
    the slot): see reference.md.
    """
    start, slot = track.frame_start, track.slot
    if track.type_id != BULLET_FROM_CANNON:
        return start
    if start > 0 and d.flags[slot][start - 1] and d.types[slot][start - 1] == track.type_id:
        return start        # the bullet was already there, out of the picture
    for frame in range(start + 1, track.frame_stop + 1):
        if d.position(slot, frame) != d.position(slot, start):
            return frame
    return start


def _name(type_id: int) -> str:
    """The event-name suffix for an object id.

    Ids 0x08 and 0x33 both hold a Bullet Bill -- the disassembly names them after the
    two spawners (frenzy and cannon) rather than after the object -- so both report
    ``BulletBill``. Everything else uses the disassembly's own name.
    """
    if type_id in ram.SMB1_BULLET_IDS:
        return "BulletBill"
    return ram.SMB1_ENEMY_IDS.get(type_id, f"Unknown0x{type_id:02X}")


def _transitions(series, predicate) -> List[int]:
    """Frames where ``predicate`` becomes true, having been false the frame before."""
    out = []
    prev = False
    for frame, value in enumerate(series):
        now = bool(predicate(value))
        if now and not prev:
            out.append(frame)
        prev = now
    return out


def generate(repvars: dict, outcome: Optional[str] = None,
             stim_file: Optional[str] = None, **defaults) -> "object":
    """Build the events DataFrame for one SMB1 repetition.

    Args:
        repvars: The repetition's ``_variables.json`` contents.
        outcome: The summary ``Outcome``. Unused: kept for the call signature the
            datasets share.
        stim_file: The repetition's ``.bk2``; unused.
        **defaults: Extra columns copied onto every row (phase, Index*, stim_file).

    Returns:
        A pandas DataFrame of events, with onsets relative to the repetition start.
    """
    port = PORT
    fs = FRAME_RATE
    d = _Vars(repvars, port)
    acc = EventAccumulator(fs, **defaults)

    _actions(acc, repvars)
    _level_events(acc, d, port)
    stomps = _enemy_events(acc, d, port)
    _player_events(acc, d, port, stomps)
    _item_events(acc, d, port)
    _environment_events(acc, d, port)

    return acc.to_frame()


# --------------------------------------------------------------------------- actions

#: Raw button -> Action/* event.
BUTTON_ACTIONS = {
    "LEFT": "Action/Left", "RIGHT": "Action/Right", "UP": "Action/Up",
    "DOWN": "Action/Down", "START": "Action/Start", "SELECT": "Action/Select",
    "A": "Action/Jump", "B": "Action/Run",
}


def _actions(acc: EventAccumulator, repvars: dict) -> None:
    """Button holds, as Action/* events carrying the raw button."""
    for button, trial_type in BUTTON_ACTIONS.items():
        series = repvars.get(button)
        if not series:
            continue
        held = False
        start = 0
        for frame, value in enumerate(series):
            if value and not held:
                held, start = True, frame
            elif not value and held:
                acc.add(trial_type, start, frame - 1, button=button)
                held = False
        if held:
            acc.add(trial_type, start, len(series) - 1, button=button)


# ---------------------------------------------------------------------- enemy events


#: Frames to search back from the life loss for the last tick of the level timer, where
#: a fall is dated from the timer (a ``_variables.json`` without ``player_y_screen``): a
#: fall into a pit takes about 250 frames.
FALL_SEARCH_FRAMES = 400

#: Frames between two ticks of the SMB1 level timer.
TIMER_TICK = 24

#: Half of the SMB1 timer tick, in frames. The stopped timer can only place the fall at
#: the last tick before it stops, which is a median 12 frames before the frame
#: Player_Y_HighPos gives; adding this back removes that bias, leaving roughly +/-12
#: frames (0.2 s).
TIMER_TICK_HALF = 12


def _stopped_timer_exit(timer, frame: int) -> Optional[int]:
    """The frame the player left the screen, dated from the level timer, if the timer has
    not ticked for more than one tick period at ``frame``; None otherwise.

    The level timer does not run while the player is below the screen. The exit is placed
    half a tick period after the last tick, and not after ``frame``.
    """
    last_tick = frame
    while last_tick > 0 and timer[last_tick] == timer[last_tick - 1]:
        last_tick -= 1
    if last_tick > 0 and frame - last_tick > TIMER_TICK:
        return min(last_tick + TIMER_TICK_HALF, frame)
    return None


def _below_screen_start(y, frame: int) -> Optional[int]:
    """First frame of the stretch below the screen that ``frame`` belongs to, from
    `Player_Y_HighPos`; None if the player is on screen at ``frame``."""
    if y[frame] <= 1:
        return None
    while frame > 0 and y[frame - 1] > 1:
        frame -= 1
    return frame


def _fall_onset(d: "_Vars", port: Port, reset_frame: int) -> int:
    """The frame the player dropped off the bottom of the screen, before `reset_frame`.

    The engine only reaches `PlayerLoseLife` about 4 s after a fall -- the game lets the
    player drop out of the level, then resets. Recording the death at the reset puts it
    seconds after anything the player saw, so the onset is walked back to the fall.

    Exact, from `Player_Y_HighPos` (`player_y_screen`), which is 1 while the player is on
    screen and more once below it: the onset is the first frame of the stretch below the
    screen that ends at the life loss. In the mario dataset the player is below the
    screen until the life loss in every fall: 243 to 257 frames in a pit, 349 to 412 in
    the 5 falls where the player sinks slowly out of an underwater area. So the walk back
    has no limit.

    A ``_variables.json`` made before the variable was recorded has the level timer only:
    the game stops the timer while the player is below the screen, so the onset is dated
    from the last tick. Against the exact onsets of the mario dataset the last tick is a
    median 12 frames early and within 24 frames in every fall, hence the half tick that
    is added to it.
    Returns `reset_frame` unchanged if neither signal is available.
    """
    y = d.scalar(port.player_y_high_var)
    if any(y):
        start = _below_screen_start(y, reset_frame)
        if start is not None:
            return start
    timer = d.timer()
    if timer is None:
        return reset_frame
    lo = max(reset_frame - FALL_SEARCH_FRAMES, 1)
    for frame in range(reset_frame - 1, lo, -1):
        if timer[frame] != timer[frame - 1]:
            return min(frame + TIMER_TICK_HALF, reset_frame)
    return reset_frame


def _fell_before_routine(d: "_Vars", port: Port, frame: int, timer) -> Optional[int]:
    """The frame the player left the screen, if the death routine that starts at
    ``frame`` found the player already below the screen; None for any other death.

    The game tests a hammer against the player's position within the screen page,
    without checking that the player is still on screen. A player who drops into a pit
    next to Hammer Brothers (W8-3) can therefore be hit after leaving the screen: the
    death routine runs, 0.3 to 2.1 s after the exit (the death music started on the exit,
    as for every fall). What the player did is fall, so the death is written as one.

    `Player_Y_HighPos` (`player_y_screen`) is more than 1 on the first frame of the
    routine: 4 of the 3,400 routine deaths of the mario dataset. Without the variable,
    the stopped timer is used: such a death has had no tick for more than one tick period
    when the routine starts (the test picks the same 4 deaths), and the exit is dated
    from the last tick, as for a fall.
    """
    y = d.scalar(port.player_y_high_var)
    if any(y):
        return _below_screen_start(y, frame)
    if timer is None:
        return None
    return _stopped_timer_exit(timer, frame)


def _falling_at_end(d: "_Vars", port: Port, timer) -> Optional[int]:
    """The frame the player left the screen, if the recording stops during a fall; None
    otherwise.

    The game takes the life about 4 s after the player drops off the screen. A recording
    that the end of the run stops inside that interval shows the fall but neither a
    death routine nor the life loss: the engine still reads normal play on its last
    frame. One repetition of the mariostars dataset, none of the mario one.

    `Player_Y_HighPos` (`player_y_screen`) is more than 1 on the last frame. Without the
    variable: on the last frame the level timer has not ticked for more than one tick
    period.

    Limit: the player also goes below the screen to leave a bonus area through its
    floor, with the engine in normal play until the game changes area. A recording that
    stops on those frames would get a ``PlayerDied/Fall`` row. The variables of the last
    frame do not tell the two apart.
    """
    last = d.n - 1
    if d.scalar(port.engine_var)[last] != ENGINE_NORMAL_PLAY:
        return None
    y = d.scalar(port.player_y_high_var)
    if any(y):
        return _below_screen_start(y, last)
    if timer is None or timer[last] == 0:
        return None
    return _stopped_timer_exit(timer, last)


def _refilled(d: _Vars, slot: int, frame: int) -> bool:
    """Whether the slot was emptied since its last visible frame: what it holds on
    ``frame`` is another object, and the short gap between the two is not bridged. A
    cannon writes a bullet into a slot for one frame and frees it; a stomped Goomba's slot
    can be taken by the next Goomba 2 frames later."""
    k = frame - 1
    while k >= 0 and frame - k <= tracking.DEFAULT_DEBOUNCE and not d.visible(slot, k):
        if not d.flags[slot][k] & 1:
            return True
        k -= 1
    return False


def _enemy_events(acc: EventAccumulator, d: _Vars, port: Port) -> set:
    """EnemyOnScreen, EnemyDefeated, EnemyHit, ShellStartedMoving, ProjectileOnScreen."""
    tracks = tracking.find_tracks(
        d.n, port.n_slots, d.visible, lambda s, f: d.types[s][f],
        split_on_id_change=True, split_at=lambda s, f: _refilled(d, s, f),
        keep=lambda tid: tid not in ram.SMB1_NON_ENEMY_IDS)
    # No merge of tracks across slots: an object of this game keeps its slot. Two tracks of
    # the same id, one ending where the other starts, are two enemies: both slots are in
    # use around the handover.
    # Bullet Bills share their ids with the cannon that fires them; keep only the ones
    # actually in flight.
    tracks = [t for t in tracks
              if t.type_id not in ram.SMB1_BULLET_IDS or _is_flying_bullet(d, t)]

    # Attribute each defeat to the visible track it belongs to, at most one per track.
    defeats = _defeat_frames(d, port)
    claimed = set()
    for track in tracks:
        for index, (slot, frame, method) in enumerate(defeats):
            if index in claimed or slot != track.slot:
                continue
            if track.frame_start <= frame <= track.frame_stop + 4:
                track.ended_defeated = True
                track.defeat = (frame, method)
                claimed.add(index)
                break

    for track in tracks:
        name = _name(track.type_id)
        acc.add(f"EnemyOnScreen/{name}", _bullet_start(d, track), track.frame_stop)
        if track.ended_defeated:
            frame, method = track.defeat
            acc.add(f"EnemyDefeated/{method}/{_name(_victim(d, track.slot, frame))}", frame)

    # Defeats that belong to no visible track are enemies killed off screen -- typically
    # a kicked shell rolling on out of view. They are real (the score goes up), so they
    # are kept, but they have no EnemyOnScreen partner.
    for index, (slot, frame, method) in enumerate(defeats):
        if index in claimed:
            continue
        type_id = _victim(d, slot, frame)
        if type_id in ram.SMB1_NON_ENEMY_IDS:
            continue
        acc.add(f"EnemyDefeated/{method}/{_name(type_id)}", frame)

    stomps = {(slot, frame) for slot, frame, method in defeats if method == "Stomp"}
    for frame, name, slot in _hit_frames(d, port):
        stomps.add((slot, frame))
        acc.add(f"EnemyHit/{name}", frame)

    for frame in _kick_frames(d, port):
        acc.add("ShellStartedMoving", frame)

    # Projectiles occupying enemy slots (Bowser flames; Bullet Bills are enemies).
    proj = tracking.find_tracks(
        d.n, port.n_slots, d.visible, lambda s, f: d.types[s][f],
        min_frames=2, split_on_id_change=True, keep=lambda tid: tid in ram.SMB1_PROJECTILE_IDS)
    for track in proj:
        acc.add(f"ProjectileOnScreen/{_name(track.type_id)}",
                track.frame_start, track.frame_stop)
    # Keep slot identity for simultaneous contacts, including two enemies of one type.
    return stomps


def _victim(d: _Vars, slot: int, frame: int) -> int:
    """The object id of the enemy acted on at ``frame``: the id its slot held on the frame
    before, since the game can change the id on the frame of the action (a winged Koopa
    knocked off the screen is given the walking Koopa's id on that frame)."""
    if frame > 0 and d.flags[slot][frame - 1]:
        return d.types[slot][frame - 1]
    return d.types[slot][frame]


def _defeat_frames(d: _Vars, port: Port) -> List[tuple]:
    """(slot, frame, method) for every enemy defeat, at the frame the kill happens.

    A defeat removes the enemy: it is the frame its slot enters the stomped-off state
    (0x20), the knocked-off state (0x22, with the cause :func:`_knock_off_cause` reads),
    or the squashed state (0x04) for an enemy that has no shell. A Koopa or Buzzy Beetle
    entering 0x04 withdraws into its shell and stays in play: that is a hit
    (:func:`_hit_frames`), not a defeat.

    The event is on the first frame of the state, not the last: the enemy is defeated
    when it is hit, not when it has finished falling off the screen, and the game moves
    the bounding box of a knocked-off enemy off screen at once (``MoveBoundBoxOffscreen``),
    so a later frame could not be matched to the enemy's EnemyOnScreen row.
    """
    out = []
    for slot in range(port.n_slots):
        state = d.states[slot]
        for frame in range(1, d.n):
            value, before = state[frame], state[frame - 1]
            if value == before:
                continue
            if value == STATE_STOMPED_OFF:
                out.append((slot, frame, "Stomp"))
            elif value == STATE_KNOCKED_OFF:
                out.append((slot, frame, _knock_off_cause(d, port, slot, frame)))
            elif value == STATE_SQUASHED and _victim(d, slot, frame) not in SHELL_IDS:
                out.append((slot, frame, "Stomp"))
    return out


def _knock_off_cause(d: _Vars, port: Port, slot: int, frame: int) -> str:
    """What knocked an enemy off the screen on ``frame``: Shell, Star, BlockBump or Fireball.

    The game has four routines that end in the knocked-off state (``ShellOrBlockDefeat``)
    and does not record which one ran. Check the preceding state and the impact
    frame in this order:

    * Shell: a kicked shell in another slot touches the enemy. A shell's first victim
      gives 500 points and each further one more, where the other three causes give 100,
      200 or 1,000; for Fire Mario, who could also have thrown a fireball past the shell,
      the cause is Shell only if the points say so.
    * Fireball impact: the exploding projectile overlaps this victim alone
      among the enemies knocked off on this frame. This takes precedence
      even when contact with invincible Mario would also be sufficient.
    * Star: the star timer is running and the player touches the enemy.
    * BlockBump: the player bumps the block a Goomba or a Hammer Bro stands on (a bump
      only stuns or turns the other enemies). Without the fire flower nothing else is
      left; for Fire Mario the enemy has to be above the player.
    * Fireball: the player is Fire Mario and none of the above applies.

    An entry that fits none is ``Other``, which is not in the vocabulary: the validation
    reports it. On the mario dataset the four causes take 1,698, 2,688, 869 and 1,319 of
    the 6,574 entries, and none is left.
    """
    before = frame - 1
    victim = _victim(d, slot, frame)
    x, y = d.position(slot, before), (d.eys[slot][before] if d.eys else None)
    placed = x is not None and y is not None
    fire = d.scalar(port.powerup_var)[before] == 2
    if placed:
        for other in range(port.n_slots):
            if other != slot and any(
                    d.states[other][k] & STATE_KICKED_BIT and d.states[other][k] != 0xFF
                    and d.flags[other][k]
                    and abs(d.position(other, k) - x) <= SHELL_REACH[0]
                    and abs(d.eys[other][k] - y) <= SHELL_REACH[1]
                    for k in (before, frame)):
                if not fire or _shell_points(d, port, victim, frame):
                    return "Shell"
                break
    if fire and fireball_hit(d, slot, frame, STATE_KNOCKED_OFF):
        return "Fireball"
    player = d.player_position(before)
    dx, dy = (x - player[0], y - player[1]) if placed and player is not None else (None, None)
    above = (dx is not None and abs(dx) <= BUMP_REACH[0]
             and -BUMP_REACH[2] <= dy <= -BUMP_REACH[1])
    if (dx is not None and d.scalar(port.star_timer_var)[before] > 0
            and abs(dx) <= STAR_REACH[0] and abs(dy) <= STAR_REACH[1]):
        # An enemy standing on the block the player's head hits on this frame is bumped
        # off, star or not: the player was rising and is stopped under it.
        if not (victim in BUMPED_OFF_IDS and above and _rise_stopped(d, frame)):
            return "Star"
    if victim in BUMPED_OFF_IDS and (not fire or above):
        return "BlockBump"
    return "Fireball" if fire else "Other"


def _rise_stopped(d: _Vars, frame: int) -> bool:
    """Whether the player's head hits a block on ``frame``: the player was rising, and the
    rise is cut by 2 px or more on the next frame (gravity takes less than 1 px per frame
    off it; the position follows the hit by one frame)."""
    if frame < 1 or frame + 1 >= d.n:
        return False
    ys = [d.player_position(f) for f in (frame - 1, frame, frame + 1)]
    if any(p is None for p in ys):
        return False
    before, after = ys[1][1] - ys[0][1], ys[2][1] - ys[1][1]
    return before < 0 and after - before >= 2


def _shell_points(d: _Vars, port: Port, victim: int, frame: int) -> bool:
    """Does the score rise, within the delay of the floating number, by an amount only a
    shell gives: 500 points or more, 1,000 for a Hammer Bro excepted?"""
    score = d.scalar("score")
    for k in range(frame, min(frame + POINTS_DELAY + 1, d.n)):
        points = (score[k] - score[k - 1]) * port.score_unit
        if points >= SHELL_CHAIN_POINTS and not (
                victim == HAMMER_BRO_ID and points == HAMMER_BRO_POINTS):
            return True
    return False


def _hit_frames(d: _Vars, port: Port) -> List[tuple]:
    """(frame, enemy name, slot) for every stomp that leaves the enemy in play.

    Two cases. A Koopa or Buzzy Beetle whose slot enters the squashed state (0x04) is
    sent into its shell, or its sliding shell is stopped: the shell stays, can be kicked,
    and the enemy walks again if left alone. A winged Koopa loses its wings: the game
    keeps the slot and its state and changes the object id to the walking Koopa's; the
    row is named after the winged one. An id change on the frame the slot is knocked off
    or stomped off is a defeat of the winged Koopa, not a wing clip.
    """
    out = []
    for slot in range(port.n_slots):
        state, types, flags = d.states[slot], d.types[slot], d.flags[slot]
        for frame in range(1, d.n):
            value, before = state[frame], state[frame - 1]
            if (value == STATE_SQUASHED and before != STATE_SQUASHED
                    and _victim(d, slot, frame) in SHELL_IDS):
                out.append((frame, _name(_victim(d, slot, frame)), slot))
            elif (WING_CLIPS.get(types[frame - 1]) == types[frame]
                    and flags[frame] and flags[frame - 1]
                    and value not in OFF_STATES):
                out.append((frame, _name(types[frame - 1]), slot))
    return sorted(out)


def _kick_frames(d: _Vars, port: Port) -> List[int]:
    """The frames on which a shell at rest is kicked and starts sliding, one per kick.

    The game sets bit 7 of the shell's state on that frame (0x04 -> 0x84, or 0x03 -> 0x83
    for a shell kicked while the enemy is coming back out). A sliding shell that leaves
    the ground and lands again (0x84 -> 0xC4 -> 0x84) was not kicked again.
    """
    out = []
    for slot in range(port.n_slots):
        state, types, flags = d.states[slot], d.types[slot], d.flags[slot]
        for frame in range(1, d.n):
            if (KICKS.get(state[frame - 1]) == state[frame] and flags[frame - 1]
                    and types[frame] in SHELL_IDS):
                out.append(frame)
    return sorted(out)


# --------------------------------------------------------------------- player events


def _player_events(acc: EventAccumulator, d: _Vars, port: Port, stomps: set) -> None:
    """PlayerDamaged, PlayerDied/*, LifeGained, PlayerState/*.

    Driven by GameEngineSubroutine rather than by counters: the engine states the player
    action on the frame it begins, whereas `lives` only drops once the death animation
    has finished (several seconds later).
    """
    engine = d.scalar(port.engine_var)
    lives = d.scalar(port.lives_var)
    timer = d.timer()

    # Damage: the engine runs the injury-blink routine.
    for frame in _transitions(engine, lambda v: v == ENGINE_INJURY_BLINK):
        acc.add(hit_label("PlayerDamaged", d, frame, stomps), frame)

    # Deaths: the engine runs the death routine. Classified by cause below, except
    # where the routine found the player already below the screen: that is a fall, and
    # it is written like the others, from the screen exit to the life loss.
    death_frames = _transitions(engine, lambda v: v == ENGINE_DEATH)
    life_losses = _transitions(engine, lambda v: v == ENGINE_LOSE_LIFE)
    death_onsets = []
    falls = []
    for frame in death_frames:
        exit_frame = _fell_before_routine(d, port, frame, timer)
        if exit_frame is None:
            label = f"PlayerDied/{_death_cause(timer, frame)}"
            if label == "PlayerDied/Enemy":
                label = hit_label(label, d, frame, stomps)
            acc.add(label, frame)
            death_onsets.append(frame)
            continue
        life_loss = next((f for f in life_losses if f > frame), d.n - 1)
        acc.add("PlayerDied/Fall", exit_frame)
        death_onsets.append(exit_frame)
        falls.append((exit_frame, life_loss))

    # The other falls do not run the death routine -- the player simply drops off the
    # screen and the engine goes straight to losing a life. Catch those separately,
    # ignoring the life losses already accounted for by a death routine.
    for frame in life_losses:
        if any(0 <= frame - df <= 400 for df in death_frames):
            continue
        onset = _fall_onset(d, port, frame)
        acc.add("PlayerDied/Fall", onset)
        death_onsets.append(onset)
        falls.append((onset, frame))

    # A recording that stops during a fall, before the game has taken the life.
    onset = _falling_at_end(d, port, timer)
    if onset is not None:
        acc.add("PlayerDied/Fall", onset)
        death_onsets.append(onset)
        falls.append((onset, d.n - 1))

    labels = _screen_labels(d, port, falls)
    screens.emit(acc, labels)
    _state_events(acc, d, port, sorted(death_onsets), screens.alive_mask(labels))

    # Extra lives. The counter can also wrap when coins hit 100, which is a 1-up too.
    for frame in range(1, d.n):
        if lives[frame] > lives[frame - 1]:
            acc.add("LifeGained", frame)


def _screen_labels(d: _Vars, port: Port, falls: List[tuple]) -> List[str]:
    """One screen label per frame; see :mod:`..screens`.

    The engine state says what the game is doing on each frame: the flagpole slide and
    walk into the castle (4, 5) are the end-of-level sequence, the death routine and the
    life loss (11, 6) the death sequence, and the entrance timer, vine climb, pipe entry
    and area entrance (0, 1, 2, 3, 7) are transitions during which the player has no
    control. Everything else is gameplay, including the brief grow / shrink / fire-flower
    freezes (9, 12) and the post-hit blink (10).

    One thing the engine cannot see: a fall leaves it at 8 while the player drops out of
    the level, so the interval from the fall to the life loss is relabelled from the
    ``PlayerDied/Fall`` timing.

    A warp zone takes the player out of the level: from that frame on the screen is the
    end of the level, as after a flagpole.

    Finally, a transition block at the start of the repetition or directly after a death
    is the level's title card -- the black "WORLD x-y / Mario x n" screen, ~2 s -- and is
    labelled LevelIntro. The 24-frame black screen between areas and the pipe / vine
    animations around it stay Transition.
    """
    engine = d.scalar(port.engine_var)
    labels = []
    for value in engine:
        if value in LEVEL_END_STATES:
            labels.append(screens.LEVEL_END)
        elif value in (ENGINE_DEATH, ENGINE_LOSE_LIFE):
            labels.append(screens.DEATH)
        elif value in TRANSITION_STATES:
            labels.append(screens.TRANSITION)
        else:
            labels.append(screens.GAMEPLAY)

    for onset, stop in falls:
        screens.fill(labels, onset, stop, screens.DEATH)

    warped = warp_frame(d.v, port.engine_var)
    if warped is not None:
        screens.fill(labels, warped, d.n - 1, screens.LEVEL_END)

    # A player who drops out of a bonus area is below the picture until the game changes
    # area (about 2 s): no play on those frames.
    high = d.v.get(port.player_y_high_var)
    if high is not None:
        for start, _, label in list(constant_runs(labels)):
            if label != screens.TRANSITION:
                continue
            first = start
            while first > 0 and high[first - 1] > 1 and labels[first - 1] == screens.GAMEPLAY:
                first -= 1
            screens.fill(labels, first, start - 1, screens.TRANSITION)

    timer = d.timer()
    for start, stop, label in list(constant_runs(labels)):
        if label == screens.TRANSITION and (start == 0
                                            or labels[start - 1] == screens.DEATH):
            card = start
            # After a death by the timer the game shows "TIME UP" before the title card:
            # that screen belongs to the death. The card and what follows it take the
            # last TIME_UP_CARD_FRAMES of the block (8 of 8 in the mario dataset).
            if (start and stop < d.n - 1 and timer is not None and timer[start - 1] == 0
                    and stop - start + 1 > TIME_UP_CARD_FRAMES):
                card = stop + 1 - TIME_UP_CARD_FRAMES
                screens.fill(labels, start, card - 1, screens.DEATH)
            screens.fill(labels, card, stop, screens.LEVEL_INTRO)
    return labels


def _state_events(acc: EventAccumulator, d: _Vars, port: Port,
                  death_onsets: List[int], alive: List[bool]) -> None:
    """PlayerState/{Small,Super,Fire,Star,HitRecovery}: one row per continuous stretch.

    The form is read straight from PlayerStatus, which the game writes on the very frame
    the mushroom or flower is collected (the same frame the engine enters 9 / 12) and on
    the frame of a hit (engine 10), so no look-ahead is needed. Form rows exist only on
    the frames where the player is alive in the level (``alive``, from the screen
    labels): they are cut at a death, since the game leaves the status set through the
    death animation and only resets it on the restart, but Mario is not Super while dead;
    and Small resumes only once the title card has gone and play restarts. Star and
    HitRecovery are the non-zero stretches of StarInvincibleTimer and InjuryTimer, cut
    at a death that falls inside them.
    """
    # A _variables.json predating the variable has no form information at all; a
    # zero-filled default would otherwise read as Small throughout.
    if port.powerup_var in d.v:
        for start, stop, value in constant_runs(d.v[port.powerup_var], keep=alive):
            name = FORM_NAMES.get(value)
            if name is None:
                continue
            acc.add(f"PlayerState/{name}", start, stop)

    for var, name in ((port.star_timer_var, "Star"),
                      (port.injury_timer_var, "HitRecovery")):
        series = d.v.get(var)
        if not series:
            continue  # _variables.json predating the variable
        for start, stop, _ in nonzero_runs(series, split_on_value_change=False):
            acc.add(f"PlayerState/{name}", start, clip(start, stop, death_onsets))


def _death_cause(timer, frame: int) -> str:
    """Classify a death that ran the engine's death routine, starting at ``frame``.

    A timeout is unambiguous: the level timer reads 0 on the first frame of the
    routine. The game kills the player one tick (24 frames) after the timer reaches 0,
    and nothing else can leave it at 0 during play. Everything else that reaches the
    death routine did so through contact, since falling off the screen bypasses it.
    """
    if timer is not None and timer[frame] == 0:
        return "Timeout"
    return "Enemy"


# ----------------------------------------------------------------------- item events

#: Sfx_BrickShatter in NoiseSoundQueue.
BRICK_SOUND_BIT = 0x01


def _brick_frames(d: _Vars, port: Port) -> List[int]:
    """The frames on which a brick breaks.

    The game queues the shatter sound on that frame, whatever else the hit awards (a coin
    or an enemy resting on the brick add their points to the same score step). The queue
    is read once per frame, so a frame that repeats the one before is the same brick.

    The sound queues of the SNES game are not recorded: the mariostars dataset reads a
    brick from the score.
    """
    sound = d.scalar(port.brick_sound_var)
    return [frame for frame in range(1, d.n)
            if sound[frame] & BRICK_SOUND_BIT and not sound[frame - 1] & BRICK_SOUND_BIT]


POWERUP_ID = 0x2E
FIREWORKS_ID = 0x16
POWERUP_NAMES = {0: "Mushroom", 1: "FireFlower", 2: "Star", 3: "1Up"}


def _item_name(d: _Vars, port: Port, frame: int) -> str:
    """Decode the item in its own slot. Keep an untyped label for legacy files."""
    values = d.v.get(port.powerup_type_var)
    return POWERUP_NAMES.get(values[frame], "Powerup") if values else "Powerup"


#: Bit 7 of a power-up's state: it has come out of its block.
POWERUP_OUT = 0x80


def _released(d: _Vars, slot: int, frame: int) -> bool:
    """Does a block release a power-up into this slot on ``frame`` while the slot still
    holds an earlier one? The state of a power-up counts up while it rises out of its
    block, then keeps bit 7 set: a state back under it is a new power-up, and the
    earlier one is gone."""
    return (frame > 0 and d.types[slot][frame] == POWERUP_ID == d.types[slot][frame - 1]
            and d.states[slot][frame] < POWERUP_OUT <= d.states[slot][frame - 1])


def _powerup_stop(d: _Vars, port: Port, track) -> int:
    """Last frame of the row of a power-up.

    On each frame the game draws the item, then tests its contact with the player, and on
    a contact empties the slot: the item is still drawn on the frame it is collected. So
    when the row ends because the slot is emptied during normal play, which is a pickup,
    it includes that frame, unless the item has dropped under the last line by then (the
    position stays in the slot's variables). It also includes the frames that follow on
    which the game does not run (the frame counter stands still): their picture is the
    same one.

    Measured on the sprite table of the replays, all 3,363 repetitions: see reference.md.
    """
    stop = track.frame_stop
    collected = stop + 1
    if (collected >= d.n or d.flags[track.slot][collected]
            or d.scalar(port.engine_var)[stop] != ENGINE_NORMAL_PLAY):
        return stop
    if d.eys[track.slot][collected] + SPRITE_DROP >= PICTURE_BOTTOM:
        return stop
    stop = collected
    counter = d.v.get(port.frame_counter_var)
    while counter and stop + 1 < d.n and counter[stop + 1] == counter[stop]:
        stop += 1
    return stop


def _item_events(acc: EventAccumulator, d: _Vars, port: Port) -> None:
    """BlockSmashed, ItemCollected/Coin, ItemOnScreen/*."""
    for frame in _brick_frames(d, port):
        acc.add("BlockSmashed", frame)

    coins = d.scalar(port.coins_var)
    for frame in range(1, d.n):
        delta = coins[frame] - coins[frame - 1]
        # The counter wraps at 100 (and awards a life), so a wrap is still a collection.
        if delta > 0 or delta <= -99:
            acc.add("ItemCollected/Coin", frame)

    # The power-up and the vine live in the last slot; springs and flags in the others.
    item_tracks = tracking.find_tracks(
        d.n, port.n_slots, d.visible, lambda s, f: d.types[s][f],
        min_frames=2, split_on_id_change=True, split_at=lambda s, f: _released(d, s, f),
        keep=lambda tid: tid in ram.SMB1_ITEM_SCENERY_IDS)
    for track in item_tracks:
        if track.type_id == POWERUP_ID:
            item = _item_name(d, port, track.frame_start)
            acc.add(f"ItemOnScreen/{item}", track.frame_start, _powerup_stop(d, port, track))
        elif track.type_id in (FLAG_ID, STAR_FLAG_ID, FIREWORKS_ID):
            continue  # Flags have separate onset events. Fireworks are omitted.
        else:
            acc.add(f"ItemOnScreen/{_name(track.type_id)}", track.frame_start, track.frame_stop)

    _pickup_events(acc, d, port)


#: Sfx_PowerUpGrab, queued on Square2SoundQueue when a power-up is collected.
SFX_POWERUP_GRAB = 0x20


def _pickup_events(acc: EventAccumulator, d: _Vars, port: Port) -> None:
    """Detect pickups, including a 1-Up whose sound was replaced by another effect."""
    sound = d.scalar(port.pickup_sound_var)
    slot = port.n_slots - 1
    lives = d.scalar(port.lives_var)
    for frame in range(1, d.n):
        if sound[frame] & SFX_POWERUP_GRAB and not sound[frame - 1] & SFX_POWERUP_GRAB:
            acc.add(f"ItemCollected/{_item_name(d, port, frame)}", frame)
        elif (d.flags[slot][frame - 1] and not d.flags[slot][frame]
              and d.types[slot][frame - 1] == POWERUP_ID
              and _item_name(d, port, frame - 1) == "1Up"
              and frame + 5 < d.n and lives[frame + 5] > lives[frame + 4]):
            # The counter increases five frames after the mushroom leaves its slot.
            acc.add("ItemCollected/1Up", frame)


# ---------------------------------------------------------------- environment events


def _environment_events(acc: EventAccumulator, d: _Vars, port: Port) -> None:
    """PipeEntered, CheckpointReached, SceneryOnScreen/Flagpole, SceneryOnScreen/Castle,
    TimerWarningStarted."""
    engine = d.scalar(port.engine_var)
    for frame in _transitions(engine, lambda v: v in PIPE_STATES):
        acc.add("PipeEntered", frame)

    # CheckpointReached is deliberately NOT emitted for SMB1. Its only candidate
    # signal, HalfwayPage ($075B), is written when the player dies past the midpoint in
    # order to place the respawn -- not when the midpoint is crossed. Verified on a w1-1
    # replay where it is non-zero only during the two death/respawn sequences. Emitting
    # it would mislabel deaths as checkpoints.

    # The flag and the star flag of the castle occupy enemy slots. Each row starts when
    # its object comes into the picture: the game loads both well ahead of the screen.
    for track in tracking.find_tracks(
            d.n, port.n_slots, d.visible, lambda s, f: d.types[s][f], min_frames=2,
            split_on_id_change=True, keep=lambda tid: tid in (FLAG_ID, STAR_FLAG_ID)):
        label = "SceneryOnScreen/Flagpole" if track.type_id == FLAG_ID else "SceneryOnScreen/Castle"
        acc.add(label, track.frame_start)

    # Timer warning: the game queues the "hurry up" music, on the tick that finds the
    # timer at 100, just before taking it to 99. The timer restarts after a death, so a
    # repetition that spans several lives can have more than one warning. The music queue
    # of the SNES game is not recorded: the mariostars dataset reads the timer.
    for frame in _transitions(d.scalar(port.music_var), lambda v: v & MUSIC_TIME_RUNNING_OUT):
        acc.add("TimerWarningStarted", frame)


# ---------------------------------------------------------------------- level events


def completion_frame(repvars: dict, engine_var: str) -> Optional[int]:
    """The frame the level is completed: the player's last action, the flagpole grab; None
    if the level never ended.

    The engine enters the flagpole slide on that frame, and the walk to the castle
    (PlayerEndLevel) 61 to 62 frames later; a level that ends without a flagpole goes
    straight to the walk. ``outcome.py`` uses the same test for ``cleared``.
    """
    ends = _transitions(repvars.get(engine_var) or [], lambda v: v in LEVEL_END_STATES)
    return ends[0] if ends else None


def warp_frame(repvars: dict, engine_var: str) -> Optional[int]:
    """The frame a warp zone takes the player out of the level, or None.

    Finishing a level also advances the world index, so a change of world or area is a
    warp only when the level never ended. ``outcome.py`` uses the same test: a warp exit
    is ``cleared``.
    """
    if completion_frame(repvars, engine_var) is not None:
        return None
    # The index is `world` / `area` in the variables of one port and `current_world` /
    # `current_level` in the other's: the key that is present is read.
    world = repvars.get("world") or repvars.get("current_world") or []
    area = repvars.get("area") or repvars.get("current_level") or []
    warped = None
    for series in (world, area):
        for frame in range(1, len(series)):
            if series[frame] != series[frame - 1]:
                warped = frame if warped is None else min(warped, frame)
                break
    return warped


def _level_events(acc: EventAccumulator, d: _Vars, port: Port) -> None:
    """LevelStarted, LevelCompleted, LevelExited/Warp."""
    acc.add("LevelStarted", 0)
    completed = completion_frame(d.v, port.engine_var)
    warped = warp_frame(d.v, port.engine_var)
    if completed is not None:
        acc.add("LevelCompleted", completed)
    if warped is not None:
        acc.add("LevelExited/Warp", warped)
