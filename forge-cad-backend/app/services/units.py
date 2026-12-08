"""Unit normalization: Fusion internal database units ↔ engineering display units.

Fusion 360 internal units (Parameter.value / ValueInput):
  length cm · area cm² · volume cm³ · angle rad · mass kg · time s
  (temperature K, pressure MPa depending on context — declared unit wins)

Rule: a parameter carries its DECLARED display unit (Parameter.unit as authored,
e.g. "mm", "in", "deg"). Raw internal values are preserved separately so the UI
can always explain the conversion ("internal 1.2 cm = 12 mm") — never silently.
"""

from __future__ import annotations

CM_PER: dict[str, float] = {
    "mm": 0.1,
    "cm": 1.0,
    "m": 100.0,
    "in": 2.54,
    "ft": 30.48,
}
SQ_CM_PER: dict[str, float] = {
    "mm2": 0.01,
    "cm2": 1.0,
    "m2": 10000.0,
    "in2": 6.4516,
}
CU_CM_PER: dict[str, float] = {
    "mm3": 0.001,
    "cm3": 1.0,
    "m3": 1000000.0,
    "in3": 16.387064,
}
RAD_PER_DEG = 0.017453292519943295

# dimension -> (unit -> factor to INTERNAL unit)
CONVERSIONS: dict[str, dict[str, float]] = {
    "length": CM_PER,
    "area": SQ_CM_PER,
    "volume": CU_CM_PER,
    "angle": {"deg": RAD_PER_DEG, "rad": 1.0},
    "mass": {"kg": 1.0, "g": 0.001, "lb": 0.45359237},
}

DISPLAY_ALIASES = {"inch": "in", "inches": "in", "degree": "deg", "degrees": "deg",
                   "radian": "rad", "°": "deg"}


def normalize_unit(unit: str | None) -> str | None:
    if not unit:
        return unit
    key = unit.strip().lower()
    return DISPLAY_ALIASES.get(key, unit.strip())


def to_internal(value: float, unit: str | None) -> tuple[float, str]:
    """Display value + declared unit -> (internal value, internal unit)."""
    u = normalize_unit(unit)
    if u is None:
        return value, ""
    for dimension, table in CONVERSIONS.items():
        if u in table:
            return value * table[u], {"length": "cm", "area": "cm2", "volume": "cm3",
                                      "angle": "rad", "mass": "kg"}[dimension]
    return value, u  # dimensionless / unknown units pass through untouched


def to_display(internal_value: float, declared_unit: str | None) -> tuple[float, str]:
    """Internal value + parameter's DECLARED unit -> (display value, declared unit).

    The internal unit is inferred from the magnitude of the declared unit's
    dimension (cm-family lengths, rad-family angles, kg-family mass).
    """
    u = normalize_unit(declared_unit)
    if u is None:
        return internal_value, ""
    for dimension, table in CONVERSIONS.items():
        if u in table:
            factor = table[u]
            return internal_value / factor, u
    return internal_value, u


def expression_for(value: float, unit: str | None) -> str:
    """Build the Fusion expression string for a proposed change, unit-correct."""
    u = normalize_unit(unit)
    return f"{value} {u}".strip() if u else f"{value}"


def validate_expression_units(expression: str, declared_unit: str | None) -> str | None:
    """Return a warning when an expression's trailing unit conflicts with the
    parameter's declared unit (e.g. value in deg on a rad parameter)."""
    parts = expression.strip().split()
    if not parts:
        return None
    trailing = normalize_unit(parts[-1])
    declared = normalize_unit(declared_unit)
    if trailing and declared and trailing != declared:
        # different units are legal in Fusion (expressions may convert), but the
        # mismatch must be surfaced, never hidden.
        return (f"Expression unit '{trailing}' differs from the parameter's declared "
                f"unit '{declared}'; the evaluated value is reported in '{declared}'.")
    return None
