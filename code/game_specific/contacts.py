"""Resolve contact sources and fireball impacts from the engine collision records."""
from . import ram


def _box(v, index, frame):
    # Each little-endian word packs x in the low byte and y in the high byte.
    start = v[f"hit_box_{2 * index}"][frame]
    end = v[f"hit_box_{2 * index + 1}"][frame]
    x, y = start & 255, start >> 8
    right, bottom = end & 255, end >> 8
    if y > bottom and (bottom - y) % 256 <= 32:
        y -= 256
    return x, y, right, bottom


def _touch(player, obj):
    left, top, right, bottom = player
    x, y, u, v = obj
    return (left < right and top < bottom and x < u and y < v
            and max(left, x) <= min(right, u)
            and any(max(top, y + offset) <= min(bottom, v + offset)
                    for offset in (-256, 0, 256)))


def fireball_hit(d, slot, frame, knocked_off):
    """Match a new explosion to one victim, even during star invincibility.

    Boxes are ordered as player, enemies, two fireballs, then misc objects.
    A fireball can explode on scenery or a different enemy on the same frame.
    Leave ambiguous matches and older recordings to the usual cause rules.
    """
    v = d.v
    for shot in range(2):
        state = v.get(f"fireball_state_{shot}")
        if (state is None or state[frame] != 0x80 or state[frame - 1] >= 0x80):
            continue
        index = 1 + d.port.n_slots + shot
        if not all(f"hit_box_{2 * index + k}" in v for k in (0, 1)):
            continue
        box = _box(v, index, frame)
        matches = []
        for other in range(d.port.n_slots):
            states = d.states[other]
            if states[frame] != knocked_off or states[frame - 1] == knocked_off:
                continue
            if not all(f"hit_box_{2 * (other + 1) + k}" in v for k in (0, 1)):
                return False
            if _touch(box, _box(v, other + 1, frame)):
                matches.append(other)
        if matches == [slot]:
            return True
    return False


def _enemy(code, state):
    if state in (32, 34, 255) or (code in (0, 1, 2, 3, 6) and state == 4):
        return "Unknown"
    if code in (0, 1, 2, 3) and state & 128:
        return "Shell"
    if code in ram.SMB1_BULLET_IDS:
        return "BulletBill"
    name = ram.SMB1_ENEMY_IDS.get(code, "Unknown")
    # Castle hazards need the same contact evidence. A firebar pivot alone
    # cannot identify the rotating segment that hit the player.
    if name.startswith("Unknown") or (code > 0x15 and name != "Bowser"):
        return "Unknown"
    return name


def hit_label(base, d, frame, stomps):
    """Preserve legacy names for old replays. Resolve only one confirmed source type."""
    v = d.v
    if "hit_box_0" not in v:
        return base
    if frame == 0:
        return base + "/Unknown"
    player = _box(v, 0, frame)
    # Two distinct objects can still agree on the source type. Keep Unknown
    # in the set so that conflicting geometry never resolves by elimination.
    candidates = set()
    for i, flags in enumerate(d.flags):
        bits = v[f"hit_enemy_{i}"]
        if flags[frame] and bits[frame] & 1 and not bits[frame - 1] & 1:
            code, state = d.types[i][frame], d.states[i][frame]
            if (i, frame) in stomps:
                continue
            name = _enemy(code, state)
            candidates.add(name if _touch(player, _box(v, i + 1, frame)) else "Unknown")
    for i in range(9):
        bits = v[f"hit_misc_{i}"]
        if bits[frame - 1] == 0 and bits[frame] == 1:
            state = v[f"hit_misc_state_{i}"]
            index = ram.MISC_BOX_START + i
            # A thrown hammer can move out of the box during the contact frame.
            touches = (_touch(player, _box(v, index, frame))
                       or (state[frame - 1] & 128 and _touch(player, _box(v, index, frame - 1))))
            candidates.add("Hammer" if state[frame] == 129 and touches else "Unknown")
    return base + "/" + (next(iter(candidates)) if len(candidates) == 1 else "Unknown")
