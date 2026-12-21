"""Variables of a synthetic repetition, for the rule tests.

A rule test builds the variables of a short repetition by hand, runs the game's generator on
them and checks the rows it writes. It needs no file of the dataset.
"""


def series(n, default=0, *spans):
    """A variable of ``n`` frames holding ``default``, with ``(start, stop, value)`` spans
    (both ends included) written over it."""
    out = [default] * n
    for start, stop, value in spans:
        for frame in range(start, min(stop, n - 1) + 1):
            out[frame] = value
    return out


def rows(events, prefix):
    """The rows whose ``trial_type`` is ``prefix`` or starts with ``prefix/``, as a list of
    ``(trial_type, frame_start, frame_stop)`` sorted by frame."""
    tt = events["trial_type"].astype(str)
    sel = events[(tt == prefix) | tt.str.startswith(prefix + "/")]
    return sorted(((r.trial_type, int(r.frame_start), int(r.frame_stop)) for r in sel.itertuples()),
                  key=lambda r: (r[1], r[0]))
