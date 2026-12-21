Super Mario All-Stars uses the object id table of Super Mario Bros. (its
`sprite_number_*` values are the SMB1 ids) and the same engine enumeration, so the `mario`
(NES) and `mariostars` (SNES) datasets share this reference: the file is the same in the
two datasets. A rule or a count that holds for one dataset only names that dataset. Where
the two games differ in a variable name, both are given as *NES / SNES*.

### The engine state variable

Most Super Mario Bros. events are read from one variable, the game's own statement of
what the player is doing. It is `GameEngineSubroutine` at `$000E`, exposed as
`player_state` on the NES and `player_action_state` on the SNES (Super Mario All-Stars
reuses the same enumeration). Values, from the disassembly's dispatch table:

| value | routine | used for |
|---|---|---|
| 0 | `Entrance_GameTimerSetup` | `Screen/LevelIntro` (the black title card, at a level start or after a life loss) or `Screen/Transition` (the black screen between areas: about 24 frames on the NES, 34 to 46 on the SNES) |
| 1 | `Vine_AutoClimb` | `Screen/Transition` |
| 2 | `SideExitPipeEntry` | `PipeEntered`, `Screen/Transition` |
| 3 | `VerticalPipeEntry` | `PipeEntered`, `Screen/Transition` |
| 4 | `FlagpoleSlide` | `LevelCompleted`, start of `Screen/LevelEnd` |
| 5 | `PlayerEndLevel` | `Screen/LevelEnd` (`LevelCompleted` if no slide came before) |
| 6 | `PlayerLoseLife` | Life counter decrement during `Screen/Death` |
| 7 | `PlayerEntrance` | `Screen/Transition` (Mario emerging from a pipe or dropping into the area) |
| 8 | `PlayerCtrlRoutine` | normal play, `Screen/Gameplay` |
| 9 | `PlayerChangeSize` | start of `PlayerState/Super` (the status byte changes on this frame) |
| 10 | `PlayerInjuryBlink` | `PlayerDamaged/{source}`; the form row ends and `PlayerState/HitRecovery` starts |
| 11 | `PlayerDeath` | `PlayerDied/Enemy/{source}` or `PlayerDied/Timeout`, start of `Screen/Death` |
| 12 | `PlayerFireFlower` | start of `PlayerState/Fire` |

Using the engine rather than counters matters because counters lag: `lives` only drops
once the death animation has finished, several seconds after the death itself.

### On-screen visibility

| Dataset | Predicate |
|---|---|
| mario, enemies | `Enemy_Flag` set **and** `EnemyOffscrBitsMasked == 0` **and** the object's position inside the recorded columns **and** `enemy_y` + 8 < 232 |
| mario, items and scenery | `Enemy_Flag` set **and** the object's position inside the recorded picture: `enemy_pageloc`·256 + `enemy_x` minus the screen's left edge (`xscrollHi`·256 + `xscrollLo`) between −8 and 248, and the same vertical test |
| mariostars | the slot is in use (`sprite_onscreen_flag_*`) **and** the object's position is inside the recorded 256 × 224 picture: `sprite_pageloc`·256 + `sprite_x` minus the screen's left edge (`scroll_x_high`·256 + `scroll_x_low`) between −16 and 256, and `sprite_y` + 8 between −16 and 224 on the vertical page of the picture |

mario, enemies:

- The offscreen bits follow the edges of the console's 256 columns, of which the recording
  leaves out 8 on each side: an enemy waits in the 8 right-hand ones before the screen
  scrolls to it. Hence the test on the position.
- The recording shows lines 8 to 231, and an object is drawn 8 lines under its position.
- The rule reads the 8-bit `enemy_y` without its vertical page (`enemy_y_high_*`), with
  which it agrees on every row. A value of 224 or more is an object under the last line,
  or one that went over the first line (a Spiny egg thrown by Lakitu); the two are told
  apart by where the object was last seen. Over the top, part of the object stays in view
  while `enemy_y` > 240.
- An enemy 24 lines high that falls out through the bottom keeps its top lines in view
  after the row ends: 2 to 4 frames for Hammer Bro, Lakitu and the jumping Paratroopa
  (2,330 rows in mario; the same types and delays in mariostars, measured on a sample),
  and 2 to 4 frames for part of the Koopas (699 Green Koopa and 43 Red Koopa rows in
  mario). An exact end needs the game's sprite table, which is not recorded.
- An enemy is drawn at its position of the frame before, so a 16-line enemy that falls out
  through the bottom also keeps a last line in view one frame after the row ends, in part
  of the rows (mario: Goomba 835 of 3,758, Spiny 930 of 2,899, Flying Cheep Cheep 5,885 of
  6,067).

mario, items and scenery (power-up, vine, spring, flag, star flag):

- The game does not keep the offscreen bits of these objects up to date.
- The recording shows columns 8 to 247 of the console's picture.

mariostars:

- `sprite_onscreen_flag_*` is the game's `Enemy_Flag`, not a visibility flag. The game
  loads a walking enemy up to 47 px beyond the right edge (a Piranha Plant, the flag, the
  castle flag and a spring 86 to 120 px beyond) and frees an object about 72 px beyond the
  left one, so the flag alone opens rows early.
- An object is drawn 8 lines under its position. The vertical page is `sprite_y_high`: 1
  the picture, 0 above it, 2 and more below. The game does not set the vertical page of
  the flag: it is ignored for that object.
- A `_variables.json` made before the positions were recorded has the flag alone.

Two objects need more than their position. The star flag stands on the castle's door
column, so `SceneryOnScreen/Castle` starts when the castle's left wall comes into the picture: 32 px
left of the star flag, 64 px for the large castle that ends the third level of a world. A
vine's position is its top: out of a block the row starts on the hit, the first leaf shows
14 to 15 frames later in mario, when the bumped block is back in place, and it stays in
view after its top has passed the first line; at the entrance of a bonus area it starts
under the last line and its row starts when its top comes into the picture (mario: first
line visible 2 frames after the row start; mariostars: the top is drawn about 4 lines
under its position and the row starts 54 frames after the vine is created; the position is
read without its vertical page, which the game leaves at 0 for this vine). Only the vine
of the item slot has a position. The first
pixels of the flagpole come into the picture 8 px after the flag's position has passed the
right edge (mariostars: the base block of the pole, whose left edge is 8 px right of the
flag's position; mario: background only while the position is in the 8 px next to the
edge), so `SceneryOnScreen/Flagpole` starts there.

Tracking. One row is one object in one slot: a change of id in the slot starts another row,
and objects are never followed from one slot to another (the game does not move them). A
run of fewer than 5 frames has no row (2 frames for items and scenery). Two runs in a
slot separated by 4 frames or fewer are one row if the slot stayed in use in between (an
object flickering at an edge), and the minimum applies to the joined run (9 rows of 5 to 7
frames in mariostars hold 3 or 4 visible frames); if the slot was emptied, they are two
objects: a cannon writes a bullet into a slot for one frame and frees it, and a stomped
Goomba's slot can be taken by the next one 2 frames later.

Rows follow the variables. The picture shows a change one frame later. The game draws an
enemy before it moves it: the sprite is at the position of the frame before, so a boundary
that the enemy's own movement produces is two frames ahead of the picture.

### Screens

| Row | Meaning | Detection |
|---|---|---|
| `Screen/Gameplay` | The player controls the character in the level. | engine 8, 9, 10, 12 |
| `Screen/LevelIntro` | The level's title card. | engine 0 (NES) / `OperMode_Task` ≠ 3 (SNES) at the start of the repetition or directly after a death: the black "WORLD x-y / Mario × n" card, and the frames up to the first frame of play. Lengths under the table |
| `Screen/Death` | The death sequence, no control. | engine 11 through 6, or from the fall (see below) to 6. After a death by the timer, also the "TIME UP" screen that precedes the title card (about 150 frames): the card and the frames after it are the last 165 frames of the block (8 of 8 in mario, on the picture) |
| `Screen/LevelEnd` | The end-of-level sequence, no control. | engine 4 then 5: flagpole slide, walk into the castle, time bonus, 7-15 s. After a warp exit: from the frame of `LevelExited/Warp` to the end of the repetition (the recording stops on that frame) |
| `Screen/Transition` | Between areas, no control. | engine 1, 2, 3, 7 and the 0 / task ≠ 3 stretch between them: pipe travel, vine climb, the exit from a bonus area, the black screen (about 24 frames on the NES, 34 to 46 on the SNES). A player who drops out of the bottom of a sky bonus area is below the picture for 121 to 130 frames before the area changes: the row starts on the first of them (`player_y_screen` > 1; 54 rows in mario, 33 in mariostars, in w2l1, w5l2 and w6l2) |

Length of a `Screen/LevelIntro` row:

- mario: 87–143 frames at the start of a repetition, 154–190 after a death. The last frame
  is the entrance into the level (engine 7): 17 frames in w1l2, w4l2 and some w4l1, where
  the player comes in with the level already on the picture.
- mariostars: 80–202 frames at the start, 85–262 after a death; the level fades out over
  the first 10–25 frames after a death. The row ends on a black picture: the level fades
  in over the 16 frames after it, inside `Screen/Gameplay` (the timer runs and the player
  can move), except in w1l2 and w4l2, where the level is on the picture for the last ~28
  frames of the row.

Every boundary was checked on rendered emulator frames. The SNES title card needs
`OperMode_Task` ($0772), which the engine variable cannot see (it idles at 8 while the
card is up); it is read out of the shipped `reset` variable, a 4-byte little-endian BCD
read at $0771 whose second byte pair is that task (1 = card, 3 = game routines). The SNES
fades in and out around the card, so those boundaries are within ~30 frames (0.5 s).

### Timing a fall death

`PlayerLoseLife` does not run when the player drops into a pit — it runs about **4 s
later**, once the game has let the player fall out of the level and is ready to reset.
Recording the death there puts it seconds after anything the player saw, so `onset` is
walked back to the first frame below the playfield page. The death is a point
event with zero duration. `Screen/Death` records the interval without player control.

| Dataset | How the fall is dated | Accuracy |
|---|---|---|
| mario | `Player_Y_HighPos` (`player_y_screen`) leaving 1 — it is 1 on 95.5% of play frames, 0 above the screen, >1 below it. The onset is the first frame of the stretch below the screen that ends at the life loss: the frame the position passes the bottom of the 256-line page, on which the death music starts (1,764 of 1,766 in mario, the 2 others one frame later). The sprite has left the 224-line picture a few frames before (mariostars: 11–12 frames for Small Mario, 7–8 for Super or Fire). | exact: in the 1,762 falls of the dataset the player is below the screen from the onset to the life loss, 243–257 frames in a pit and 349 to 412 in the 5 where the player sinks slowly out of an underwater area |
| mariostars | the same variable (`player_y_screen`, `$00BB`) | exact: all 500 falls start on that frame. The life counter decreases 243–257 frames later in 498 cases (the two others are the recording that stops during a fall and the fall that ends in the death routine). A `_variables.json` made before the variable was recorded has the level timer only (the game stops it while the player is below the picture): last tick plus half a tick, −12 to +11 frames from the exact onset |

The `scroll_x_low` freeze was also tested as a proxy for a recording without the height and
is worse than the timer (only 77% within 0.4 s, p10 −50 frames).

#### A fall that ends in the death routine

The game tests a hammer against the player's position within the screen page, without
checking that the player is still on screen. A player who drops into a pit next to
Hammer Brothers can therefore be hit after leaving the screen: the death routine runs,
0.3 to 2.1 s after the exit (the death music started on the exit, as for every fall).
What the player did is fall, so the death is written `PlayerDied/Fall`, at the screen
exit like any other fall. It happens 4 times in mario and once in
mariostars, all in w8l3.

| Dataset | How it is recognised |
|---|---|
| mario | `player_y_screen` > 1 on the first frame of the death routine: exact. They are the only 4 of the 3,400 routine deaths that start below the screen. |
| mariostars | The same test on `player_y_screen`: the one such death of the dataset. Without the variable: the level timer has not ticked for more than one tick period (24 frames) when the death routine starts (54 frames for that one, 24 at most for the 929 other routine deaths). |

#### A recording that stops below the screen

A recording that stops during a fall, before the game takes the life, has a
`PlayerDied/Fall` row at the exit frame: the player is below the screen
(`player_y_screen` > 1) and the engine in normal play on the last frame (once, mariostars
sub-05 ses-003 w8l2 rep-002).

Limit: the player is also below the screen, with the engine in normal play, while dropping
out of the bottom of a sky bonus area (see `Screen/Transition`). The variables of the last
frame do not tell the two apart, so a recording that stopped on those frames would get a
`PlayerDied/Fall` row. It does not happen in either dataset: mario has no recording that
stops below the screen, and the one of mariostars is in a level without such an area.

### Player

| Event | Description | Detection |
|---|---|---|
| `PlayerDamaged/{source}` | Hit, losing the current power-up state. | `player_state` / `player_action_state` transitions to **10** (`PlayerInjuryBlink`). |
| `PlayerDied/Enemy/{source}` | Killed by an enemy or other damaging object. | Engine transitions to **11** (`PlayerDeath`), with the player on screen and time left on the level timer. |
| `PlayerDied/Fall` | Fell into a pit. | Engine transitions to **6** (`PlayerLoseLife`) with no **11** in the preceding 400 frames — a fall bypasses the death routine. `onset` is walked back to the frame the player left the screen (see above); `duration` is zero. Also a death routine that starts with the player already below the screen (see above), and a recording that stops during a fall, before the life is lost: the exit remains the event frame (once, mariostars sub-05 ses-003 w8l2 rep-002). |
| `PlayerDied/Timeout` | The level timer ran out. | Engine transitions to **11** with the level timer at 0 on that frame: the game kills the player one tick (24 frames) after the timer reaches 0. The timer is `time` on the NES and the digits `time_hundreds`, `time_tens`, `time_units` on the SNES. 8 deaths in mario, none in mariostars. |
| `LifeGained` | Gained an extra life: a 1-up mushroom, the hundredth coin, or the 1-up of a chain of defeats. | `lives` increases. mariostars: not when the life comes only from the coin tally the savestate carries (`player_coins` passes 100 while `coins`, the counter on screen, does not; see *Extra lives and the coin tally of the savestates* in the mariostars README). Counts under the table. |
| `PlayerState/Small`, `PlayerState/Super`, `PlayerState/Fire` | The form the player is in, one row per continuous stretch. Together they tile the frames on which the player is alive in the level. | Maximal runs of `player_status` == **0** / **1** / **2** over the alive frames (outside `Screen/Death` and `Screen/LevelIntro`). `PlayerStatus` is written on the very frame the item is collected (engine **9** / **12**) and on the hit frame (engine **10**), so the row starts and ends on those frames. A row is cut at a death and Small resumes once the title card has gone. |
| `PlayerState/Star` | Star invincibility, whole period. | Non-zero run of `star_timer` (`StarInvincibleTimer`, $079F / $07AF): 35 → 0 on the 21-frame interval clock, ~730 frames. The row is the invincibility: it ends when the timer reaches 0. The player keeps the star colours a little longer on the picture: 1 to 2 frames in mario, about 20 in mariostars, where a hit 3 or 4 frames after the row end counts. Cut at a fall that happens inside it (67 rows in mario, 29 in mariostars): the timer goes on, the player is gone. |
| `PlayerState/HitRecovery` | Post-hit invulnerability: the ~3.5 s after a hit during which `InjurePlayer` ignores enemy contact and the player blinks. | Non-zero run of `injury_timer` (`InjuryTimer`, $079E / $07AE, **new**): 8 → 0 on the interval clock, paused during the shrink animation. The SNES game also loads the timer, with 4, when the player goes down a pipe: in mariostars a run is a `HitRecovery` only if it starts at 8, which is the frame of a `PlayerDamaged/{source}` row. Cut at a fall, like `PlayerState/Star` (30 rows in mario, 7 in mariostars). |

**Contact source for deaths and injuries**

The engine transition determines the event frame. Only enemy deaths and nonfatal
hits receive a source. Each hit produces one row. Falls and timeouts keep their
own labels. To count hits, include all suffixes of both families.

On the hit frame, bit 0 of `hit_enemy_*` must rise for an active slot. The player
and object rectangles in `hit_box_*` must overlap or share an edge. Each pair of
little-endian words encodes the two corners as x in the low byte and y in the high
byte. Vertical coordinates wrap at 256. The NES has six enemy slots and the SNES
has ten. For each source slot, a stomp on the hit frame excludes
that slot from attribution. This includes both a defeated enemy
(`EnemyDefeated/Stomp`) and a surviving enemy (`EnemyHit`). Examples include
a Koopa or Buzzy Beetle withdrawing into its shell, a moving shell stopped
by a stomp and a Paratroopa losing its wings. Simply finding an enemy in
a shell state does not establish a new stomp. A moving shell is labelled
`Shell`. A simultaneous defeat by another object provides no such exclusion.

Several confirmed contacts can determine a single source type, for example
two Goombas. This does not identify an individual object. Any unresolved
contact or disagreement between source types keeps the label `Unknown`.

**Transfer to other SMB1 recordings.** The rules assume the same engine and
RAM layout. Two observed double contacts in Mario illustrate the rule.
In 5-3 the stomped Bullet Bill leaves a Goomba as the source. In 8-2 the
jumping green Paratroopa loses its wings (0x0E to 0x00) on the death frame,
leaving a Bullet Bill as the source. Other combinations are tested with
synthetic inputs. Castle levels are absent from both datasets. The decoder accepts `Podoboo` (0x0C), `BowserFlame` (0x15)
and `Bowser` (0x2D) only if the usual contact edge and overlap are present.
Check these signals on real castle recordings before relying on coverage.
Firebars remain unresolved because the pivot box does not establish contact
with a rotating segment.

A thrown `Hammer` is separate from direct contact with a `HammerBro`. The projectile
requires a 0 to 1 transition in `hit_misc_*` and a matching `hit_misc_state_*` of
129. If it has already moved past the player, compare its previous active rectangle
with the current player rectangle. This accounts for 79 of 640 hammer contacts
across the two games. Missing, conflicting or unrecognised evidence yields
`Unknown`. These sources are inferred from replay signals. The rules assign a source
type to all 5,696 hits across the two datasets. This measures coverage, not accuracy.

Old variables files without `hit_box_0` retain the legacy labels `PlayerDamaged`
and `PlayerDied/Enemy`. Regenerate the variables and summaries with the matching
stimuli integration before generating the new annotations.

`LifeGained` rows:

- mario, 358 rows. 353 come 5 frames after the last frame of a 1-up mushroom's
  `ItemOnScreen/1Up` row ("1UP" is already on the picture), and 1 comes 6 frames after
  it (the mushroom was taken under the last line of the picture). 1 is a 1-up mushroom
  taken at the left edge 74 frames after its row ended. 3 are not preceded by a mushroom's
  row (the hundredth coin, a chain of defeats).
- mariostars, 95 rows: 92 1-up mushrooms (5 frames after the mushroom is taken) and 3
  chains of defeats by a kicked shell. The 148 lives that come from the tally of a
  savestate have no row.

> On the SNES, `player_status`, `injury_timer` and `star_timer` are new in this release
> ($7E0756, $7E07AE, $7E07AF). The shipped `player_powerup` ($0578) and `star_power_timer`
> ($0553) hold unrelated bytes (values like 82 and 107, constants rather than a countdown)
> and are no longer read; see `ram.SMAS_CANDIDATES` for how the real ones were found.
>
> Other keys of the SNES `data.json` whose names mislead, kept as they are so that the
> variables files do not change (`ram.MISLABELLED`): `current_level` ($075F) holds the
> world number and `current_world` ($0760) the area number, the two names being swapped;
> `player_screen_number` is the same byte as `sprite_onscreen_flag_2`; `player_x_low`
> ($5E) is not the low byte of the player's X, which is `player_x_posLo` ($0219);
> `sprite_onscreen_flag_*` is the slot-in-use flag, not a visibility flag; the key
> `world ` ends with a space.
>
> `player_status` is a variable added in this release, reading `PlayerStatus` at `$0756`
> as a single byte. The pre-existing `powerstate` reads the same address as 4-byte BCD,
> which mixes in the neighbouring death flag and reports values like 10000. Use
> `player_status`.

### Items and blocks

| Event | Description | Detection |
|---|---|---|
| `ItemCollected/Coin` | Collected a coin. | `coins` / `player_coins` increases, or drops by ≥99 (the counter wraps at 100 and awards a life). |
| `ItemCollected/{Mushroom,FireFlower,Star,1Up}` | The player collected the named item. | mario: the pickup sound is queued. mariostars: the power-up of the item slot disappears next to the player during normal play. Details under the table. |
| `ItemOnScreen/{Mushroom,FireFlower,Star,1Up}` | A block was hit and releases a mushroom, flower, star or 1-up mushroom: the row opens on the hit, 17 to 20 frames before the item is drawn. | The item slot holds object id **`0x2E`** (`PowerUpObject`), inside the picture. A row that ends in a pickup ends on the last frame the item is drawn. Details under the table. |
| `BlockSmashed` | Destroyed a brick from below. | mario: the game queues `Sfx_BrickShatter` (bit `0x01` of `NoiseSoundQueue`, `sfx_register_1`) on the frame the brick breaks, whatever else the hit awards. mariostars (sound queues not recorded): `score` rises by an amount ending in **50** (50 for the brick alone, 250 with a coin resting on it, 150 or 450 with an enemy) with the player airborne on the frame or the one before (`jump_airborne` ∈ {1,2}), before the level ends: the end-of-level bonus also pays 50 points per unit of time. |

The item type comes from `powerup_type` (NES) or `powerup_entity_type` (SNES).
Values 0, 1, 2 and 3 mean Mushroom, FireFlower, Star and 1Up respectively.
The appearance uses the first frame of the track. The pickup uses the contact frame
on NES and the last occupied frame before removal on SNES. Legacy files without a
subtype keep the generic Powerup label. Each `ItemCollected/1Up` is a pickup.
`LifeGained` marks the later counter increase, which makes the life available within
the current repetition. The latter can also follow a coin or a chain of defeats.
Count only the pickup when counting items.

Pickup timing

- mario: the pickup routine queues `Sfx_PowerUpGrab` (bit `0x20` of `Square2SoundQueue`,
  `sfx_register_2`) on the pickup frame. For two 1-Ups another sound occupies the
  register (0x08). The 1-Up leaves the active item slot and the life counter rises
  five frames later. These two signals also identify the pickup when its sound is
  masked. For the other three item types the pickup is
  on the last frame of the item's `ItemOnScreen` row in 3,023 of the 3,026 rows; on the
  frame before it in the 2 pickups after which the game skips a frame; 1 item is taken 29
  frames after it left the picture.
- mariostars (sound queues not recorded): the power-up of the item slot disappears within
  16 px and 32 px in height of the player, with the engine in normal play (**8**) on the
  frame before. A 1-up is `powerup_entity_type` 3. Of the 1,481 power-ups of the dataset
  that end, 1,346 end this way (865 mushrooms, 184 flowers of which 50 taken by Fire
  Mario, 205 stars, 92 1-ups) and 135 do not: 94 leave the picture during play (61 below,
  32 left, 1 right), 40 are removed by the restart after a death and 1 is replaced by a
  vine out of another block.

Last frame of an on-screen power-up row

- mario: on each frame the game draws the item, then tests its contact with the player and
  empties the slot, so the item is still drawn on the pickup frame. The row includes that
  frame (the slot is emptied during normal play, engine **8**) and the frames after it on
  which the game does not run (`frame_counter` unchanged: 2 rows); not when the item is
  under the last line of the picture by then (1 row). Checked on the game's sprite table in
  a replay of every repetition: the last frame with a pixel of the item in the picture is
  the last frame of the row in 3,378 of the 3,378 rows that end in a pickup. On the
  recording the item can be missing from that frame when more than 8 sprites share its
  lines (4 of 802 rows looked at).
- mariostars: the game takes the item's sprites out on the pickup frame, and the row ends
  on the frame before (the last drawn frame in 331 of the 331 pickups of 403 replayed
  repetitions).
- A power-up row that ends another way (the item leaves the picture, or the area changes)
  can end 1 frame after the last drawn frame, 2 at most (mario: 318 of 806 rows).

Fireworks during the level ending are omitted from the item annotations.

### Enemies

| Event | Description | Detection |
|---|---|---|
| `EnemyOnScreen/{type}` | An enemy became visible. | A visible track opens in an object slot. Type from `enemy_id_*` / `sprite_number_*` decoded through the SMB1 object table. `duration` spans the visible lifetime. |
| `EnemyDefeated/Stomp/{type}` | Defeated by jumping on it: the enemy is removed. | `Enemy_State` / `sprite_state_*` enters **32** (stomped and dropping off the screen: Bullet Bill, Lakitu, flying Cheep Cheep, Hammer Bro), or enters **4** (squashed) for an enemy without a shell. |
| `EnemyHit/{type}` | Jumped on, and still in play. | The same array enters **4** for a Koopa or Buzzy Beetle (into its shell, or its sliding shell stopped); or the object id of a winged Koopa changes to the walking Koopa's while the state stays (wings removed; named after the winged Koopa). |
| `ShellStartedMoving` | A shell at rest is kicked and starts sliding. | The same array goes from **4** to **132** (0x84), or from **3** to **131** (0x83): a shell that fell and landed (4 → 2 → 3) and is kicked from there (11 rows in mario, 3 in mariostars). A sliding shell that leaves the ground and lands (132 -> 196 -> 132) gives no row. |
| `EnemyDefeated/{Shell, Star, BlockBump, Fireball}/{type}` | Knocked off the screen, by a kicked shell, by the invincible player, by a bump of the block it stands on, or by a fireball. | The same array enters **34** (0x22). The tests below infer the cause from the state before impact, the collision on the impact frame and, for shells, the score. |
| `ProjectileOnScreen/{type}` | A Bowser flame is on screen. | A visible track whose object id is **`0x15`** (BowserFlame). Bullet Bills are **not** here — see below. |

The first matching rule determines the cause of a knocked-off defeat.

1. **Shell** requires a kicked shell (state bit 7) in another slot within 24 px
   horizontally and 28 px vertically. For Fire Mario, the score must also rise by at
   least 500 points on the defeat frame or within the next eight frames. A shell's
   first victim gives 500 points and subsequent victims give more. A Hammer Bro's
   1,000-point step does not count as evidence for a shell.
2. **Fireball** takes priority over star proximity when Fire Mario's shot starts
   exploding and its collision box intersects exactly one enemy entering state 34
   on that frame. Assign the shot to that enemy only. Each of the two
   `fireball_state_*` bytes (base `0x24` on NES and `0x33` on SNES) must be checked
   separately for a change from below `0x80` to `0x80`. The two shot boxes follow
   the enemy slots in `hit_box_*`. An ambiguous match or missing collision data
   leaves the decision to the remaining rules.
3. **Star** requires a running star timer and an enemy within 20 px horizontally and
   36 px vertically of Mario. An enemy above Mario in the block-bump region when his
   rise stops is attributed to the block instead (two Hammer Bros in mario).
4. **BlockBump** applies to Goombas and Hammer Bros. For Fire Mario the enemy must
   also be within 32 px horizontally and 16 to 64 px above him.
5. **Fireball** is the remaining explanation when the player is Fire Mario.

The event uses the first frame of the defeat state. A direct shot can coincide with
a lethal star contact. By convention, the matching impact wins even if either hit
alone would have sufficed. This rule moves four Goombas in mario and three in
mariostars from Star to Fireball, without changing their event times.

An enemy can be defeated outside the recorded picture: a shell or a fireball reaches it
just beyond an edge, or (mario) in the 8 columns the recording leaves out. Its
`EnemyDefeated` row then has no `EnemyOnScreen` row of its enemy on the frame or in the 2
frames before (41 rows in mario, 2 in mariostars).

A defeat names both the method and the species, e.g. `EnemyDefeated/Stomp/Goomba`.

**Object ids that are not enemies** and are excluded from `Enemy_*`: moving platforms and
lifts (`0x24`–`0x2C`), items and scenery (`0x16`, `0x2E`, `0x2F`, `0x30`, `0x31`, `0x32`,
`0x35`, `0x36`), the warp-zone object (`0x34`), spawner/control objects (`0x17`, `0x18`)
and the Bowser flame (`0x15`).

`GreyCheepCheep` (id `0x0A`) keeps the name of the NES game in both datasets: the SNES game
draws it green.

#### Bullet Bills are enemies, and live under two ids

A Bullet Bill can be stomped for points and kills the player on contact, so it is an
enemy rather than a projectile. It occupies **two** object ids depending on which spawner
made it — `0x08` from a frenzy, `0x33` from a cannon — and the disassembly names both
after the spawner rather than after the object. Both decode to `BulletBill`.

Most Bullet Bills have id `0x33`: over 120 mario replays it accounts for **331** flying
runs against 90 for `0x08` (mariostars: 283 against 43). Runs of the two ids are
indistinguishable in motion — both travel at a median **1.5 px/frame**.

A cannon writes its bullet into a free slot, at the cannon, and the bullet moves in X on
every frame of play after that one. The game has already drawn the objects of the frame
when the slot is filled, so the bullet has no sprite on it: its row starts on the frame of
its first move, the first on which it is drawn.

- The first move is on the next frame; 15 frames after the slot is filled when the bullet
  is written during the fade-in of a level (27 rows in mariostars). In 3 rows of mario a
  power-up pickup stops the game on the frame of the shot: the row starts on the frame
  after the slot is filled, the bullet is drawn from then and first moves 55 frames later.
- On the first frame of the row mario shows 4 or 10 pixels of the bullet's nose beside the
  cannon, and half of the bullet 5 frames later; mariostars shows the smoke of the shot in
  front of the cannon and 0 or 1 pixel of the bullet itself, which is out of the cannon
  (40 pixels or more) 7 frames later.
- Checked on replays (mario: the game's sprite table and the background of the save state,
  772 repetitions; mariostars: the frame drawn with and without the sprites of the slot,
  60 repetitions): the first frame with a pixel of the slot's sprites on the picture is
  the first frame of the row in 1,445 of 1,446 rows (mario; in the other one the slot's
  sprites still hold the squashed Goomba that had the slot until then) and 447 of 447
  (mariostars).
- The minimum of 5 frames counts from the frame the slot is filled: 2 rows of mario last 4
  frames.
- A bullet that is already in its slot when it comes into the picture (all those of a
  frenzy, id `0x08`) starts its row when its position enters the picture, which is one
  frame before its first pixel in about 3 rows of 4.
- A Bullet Bill track whose position is the same on all its frames has no row. A track is
  a stretch of 5 frames or more that one bullet spends inside the picture. There are 8
  such tracks in mario and 17 in mariostars:
  - mario, 8: a cannon bullet created 1 or 2 frames before the freeze of a death by an
    enemy. It stays at its cannon until the level is loaded again, 210 to 217 frames.
  - mariostars, 1: the same case (225 frames).
  - mariostars, 14: a cannon bullet created while the player is below the screen in a
    fall. In mariostars the objects do not move on those frames and the cannons go on
    firing; in mario the objects go on moving, and such a bullet has its row. 12 of the
    14 stay at their cannon until the level is loaded again (29 to 250 frames, two of
    them in the same fall), 2 until the end of a recording that stops before that (27
    and 233 frames).
  - mariostars, 2: a bullet in flight that comes into the picture, one column wide at
    the right edge, on the last frame on which it moves. One is a cannon bullet, one
    frame before the freeze of a death by an enemy (255 frames; its earlier stretch in
    the picture has a row); the other is a frenzy bullet, on the frame the player goes
    below the screen (262 frames).

  On the picture, the 8 bullets of mario are visible at their cannon during the freeze
  (the whole bullet in 2, its nose in 6: 1,689 frames without a row). Of the 15 bullets
  of mariostars that stay at their cannon, 1 is visible (223 frames). The 2 bullets in
  flight were not looked at on the picture. A bullet that came out and was then frozen,
  or stomped, keeps its row.

#### Piranha Plants count only while out of the pipe

A Piranha Plant holds its slot for the whole cycle — rising, waiting, retracting, then
sitting inside the pipe — and the offscreen bits describe only the horizontal edges, so
the slot reads as visible even while the plant is hidden and cannot touch the player.

A plant becomes visible when its Y position is at least **2 px** above its own
lower stop. The game stores this position in `piranha_rest_y_*` (base `0x434` on NES
and `0x43D` on SNES). Read it separately for each slot and pipe location, ignoring
zeroes and the falling body. The nonzero values must agree, align to a 16 px tile
and place every live sample within the plant's 24 px travel. This works even if
Mario exits a pipe and the recording only captures part of the plant's rise.
It removes the hidden part of nine appearances in each dataset.

With missing or inconsistent stop data, estimate the lower stop from the maximum Y
when the observed travel spans at least 20 px or a stationary plant sits on a known
resting line (96, 112, 128, 144, 160 or 176 px). Otherwise retain the slot visibility
estimate. For both the plant and fireball rules, regenerate replay variables with
the updated `stimuli` integration before generating annotations.

A row is one emergence.

`Enemy_State` is **0** for the entire cycle, so it cannot serve.
The travel is the same on the SNES: 24 px in 6,172 of the 6,340 stretches of the
mariostars dataset, read on the frames the plant is alive.

Note that **id `0x00` is Green Koopa**, a real enemy — a zero id does not mean an empty
slot. Slot occupancy is given by `Enemy_Flag`, not by the id.

The NES game has 6 object slots, the last one for the power-up and the vine. The SNES game
has 10 (`sprite_*_0` to `_9`): 0 to 8 for enemies and scenery, 9 for the power-up and the
vine.

### Environment and level

| Event | Description | Detection |
|---|---|---|
| `PipeEntered` | Entered a pipe. | Engine transitions to **2** (`SideExitPipeEntry`) or **3** (`VerticalPipeEntry`). |
| `SceneryOnScreen/Flagpole` | The end-of-level flagpole came on screen. | An object slot holds id **`0x30`** (`FlagpoleFlagObject`) and the flag's position is 8 px or more inside the picture (see the visibility rules). |
| `SceneryOnScreen/Castle` | The end-of-level castle came on screen. | An object slot holds id **`0x31`** (`StarFlagObject`) and the left wall of the castle it stands on is inside the picture. |
| `TimerWarningStarted` | The game began warning that time is short. | NES: bit **`0x40`** of `event_music_queue` (the game's own "time running out" music cue). SNES: the level timer, read from its three digits, going from 100 to 99 while it runs in play. The game queues the warning on the tick that finds the timer at 100, just before taking it to 99, so this is the frame of the cue on the NES. One event per warning: the timer restarts after a death, so a repetition that spans several lives can have more than one. |
| `LevelStarted` | A gameplay attempt began. | Frame 0 of the repetition. |
| `LevelCompleted` | The level was finished: the player's last action, the grab of the flagpole. | Engine transitions to **4** (`FlagpoleSlide`), on the frame the flagpole is grabbed; the walk to the castle (**5**, `PlayerEndLevel`) starts 61 to 62 frames later. A level that ends without a slide is completed on the transition to **5**. It is the first frame of `Screen/LevelEnd`. |
| `LevelExited/Warp` | The player left through a warp-zone pipe. | The `world` / `area` index changes **and** the level never ended. Only fires on w1-2 and w4-2, the two warp-zone levels. |

> **`CheckpointReached` is deliberately not emitted.** Its only candidate signal,
> `HalfwayPage` (`$075B`), is written when the player *dies* past the midpoint in order to
> place the respawn — not when the midpoint is crossed. In a sampled w1-1 replay it is
> non-zero only during the two death/respawn sequences.

### Controller actions

| Event | NES | SNES |
|---|---|---|
| `Action/Left`, `Action/Right`, `Action/Up`, `Action/Down` | D-pad | D-pad |
| `Action/Jump` | `A` | `B`, `A` |
| `Action/Run` | `B` | `Y`, `X` |
| `Action/Start` | `START` | `START` |
| `Action/Select` | `SELECT` | `SELECT` |

### Repetition outcomes

`Outcome` says how the repetition ended, not why. A repetition spans all the player's
lives.

| `Outcome` | Rule |
|---|---|
| `cleared` | The player left the level alive. The level ended: the engine entered the flagpole slide (**4**) or its end-of-level routine (**5**, `PlayerEndLevel`), which is the `LevelCompleted` event; or the player took a warp zone, which ends the repetition in another world (the world or area index changes: `LevelExited/Warp` instead of `LevelCompleted`; 148 repetitions of mario, 84 of mariostars). |
| `failed` | The repetition ended on the loss of the last life: `lives` is below 0 on the last frame. |
| `interrupted` | Neither: the recording stops in the middle of play with lives left. It happens once (mariostars sub-05 ses-003 w8l2 rep-002: the player regained a life after each of five deaths, and the run ended during a sixth fall). |

The cause of a failure is the last `PlayerDied/*` event of the repetition.

### Provenance

RAM addresses and value tables are taken from published sources and each was verified
against an independent signal before being used:

- **Super Mario Bros.** — [1wErt3r's SMBDIS.ASM](https://gist.github.com/1wErt3r/4048722)
- **Super Mario All-Stars** — [Data Crystal's partial RAM map](https://datacrystal.tcrf.net/wiki/Super_Mario_All-Stars_(SNES)/RAM_map),
  plus the empirical finding that its object ids match SMB1's verbatim

Cross-port agreement between the NES and SNES versions is checked by V2, which compares
the enemy roster of each level on the two consoles.
