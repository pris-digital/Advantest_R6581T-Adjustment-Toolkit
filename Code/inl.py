"""INL analysis and HOSEI coefficient math for the R6581T 10 V range.

No instrument access here, so it can be tested and rerun on logged data.
The formulas follow section 14.3 of the service manual (in resources/).
"""
import re

import pandas as pd

# Set points (V). Each coefficient is the slope of one segment between them.
COARSE_POINTS = [-10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10]
FINE_POINTS = [-0.1, -0.08, -0.06, -0.04, -0.02]
SWEEP_POINTS = [float(v) for v in COARSE_POINTS + FINE_POINTS]


def analyse(data):
    """Average the readings per set point and remove offset and +10 V gain.

    Returns a DataFrame indexed by set voltage with columns RefINL, DutINL
    (both against the source) and Diff (DUT minus reference).
    """
    mean = data.groupby(data["SetVolts"].round(5))[["RefVolts", "DutVolts"]].mean()

    missing = [v for v in SWEEP_POINTS if v not in mean.index]
    if missing:
        raise ValueError(f"No readings for set points: {missing}")

    result = pd.DataFrame(index=mean.index)
    for column, name in (("RefVolts", "RefINL"), ("DutVolts", "DutINL")):
        values = mean[column] - mean.loc[0.0, column]
        result[name] = values - values.loc[10.0] / 10 * mean.index
    result["Diff"] = result["DutINL"] - result["RefINL"]
    return result


def coefficients(diff):
    """H0..H15 that cancel `diff` (DUT minus reference, indexed by set voltage),
    assuming it was measured with H0..H14 = 0 and H15 = 1."""
    # Extra gain error of the negative side, seen at -10 V
    neg_scale = diff[-10.0] / 10
    # Below zero, take that gain error out before computing the slopes
    d = {v: e + neg_scale * v if v < 0 else e for v, e in diff.items()}

    def slope(a, b):
        return (d[a] - d[b]) / abs(a - b)

    h = [slope(a, a + 2.0) for a in (0.0, 2.0, 4.0, 6.0, 8.0)]     # H0..H4
    fine = [0.0, -0.02, -0.04, -0.06, -0.08, -0.1]
    h += [(d[b] - d[a]) / 0.02 for a, b in zip(fine, fine[1:])]    # H5..H9
    h.append((d[-2.0] - d[-0.1]) / 1.9)                            # H10
    h += [slope(a - 2.0, a) for a in (-2.0, -4.0, -6.0, -8.0)]     # H11..H14
    h.append(1 + neg_scale)                                        # H15
    return h


def combine(old, new):
    """Apply a measured correction on top of the constants active during the
    sweep. H0..H14 are additive, H15 is a multiplier."""
    total = [round(o + n, 8) for o, n in zip(old[:15], new[:15])]
    total.append(round(old[15] * new[15], 8))
    return total


def parse_hosei(reply):
    """Turn a CAL:INT:DCV:HOSEI? reply into [H0, ..., H15]."""
    pairs = re.findall(r"(\d+)\s+([+-]?\d+\.\d+E[+-]\d+)", reply)
    values = {int(i): float(v) for i, v in pairs}
    if any(i not in values for i in range(16)):
        raise ValueError(f"Unexpected HOSEI reply: {reply!r}")
    return [values[i] for i in range(16)]
