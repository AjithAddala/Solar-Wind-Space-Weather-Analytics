"""Shue et al. (1998) empirical magnetopause model.

Line-for-line port of src/utils/shue.js. The formulas are:

    r0    = (10.22 + 1.29 * tanh(0.184 * (Bz + 8.14))) * Pdyn ** (-1 / 6.6)
    alpha = (0.58 - 0.007 * Bz) * (1 + 0.024 * ln(Pdyn))
    r(th) = r0 * (2 / (1 + cos th)) ** alpha

JS `??` semantics are preserved exactly: a *missing* value (None/undefined)
falls back to the default, while a NaN propagates through the arithmetic the
way it does in JavaScript. That distinction matters because callers use NaN
to mean "instrument saturation" and rely on it poisoning the result rather
than being silently replaced with a plausible number.
"""
from __future__ import annotations

import math
from typing import Optional

# Shue's own defaults for a missing measurement: quiet IMF, nominal pressure.
DEFAULT_BZ_NT = 0.0
DEFAULT_PDYN_NPA = 2.0
# ln(Pdyn) and Pdyn**(-1/6.6) both blow up at zero, so both terms share this floor.
PDYN_FLOOR_NPA = 0.1


def _bz(bz: Optional[float]) -> float:
    """`bz ?? 0` — None means "not measured", NaN means "measured badly"."""
    return DEFAULT_BZ_NT if bz is None else float(bz)


def _pdyn(pdyn: Optional[float]) -> float:
    """`Math.max(0.1, pdyn ?? 2)`, including JS's NaN behaviour.

    JavaScript's Math.max returns NaN if any argument is NaN; Python's max()
    would return 0.1 instead because every NaN comparison is False. Handled
    explicitly so the two implementations agree.
    """
    p = DEFAULT_PDYN_NPA if pdyn is None else float(pdyn)
    if math.isnan(p):
        return p
    return max(PDYN_FLOOR_NPA, p)


def magnetopause_r0(bz: Optional[float], pdyn: Optional[float]) -> float:
    """Subsolar standoff distance in Earth radii."""
    b, p = _bz(bz), _pdyn(pdyn)
    return (10.22 + 1.29 * math.tanh(0.184 * (b + 8.14))) * p ** (-1 / 6.6)


def flaring_alpha(bz: Optional[float], pdyn: Optional[float]) -> float:
    """Flaring parameter — how fast the boundary opens toward the flanks/tail."""
    b, p = _bz(bz), _pdyn(pdyn)
    return (0.58 - 0.007 * b) * (1 + 0.024 * math.log(p))


def shue_radius(theta: float, r0: float, alpha: float) -> float:
    """Magnetopause radius (Re) at angle theta (rad) from the sunward axis."""
    return r0 * (2 / (1 + math.cos(theta))) ** alpha
