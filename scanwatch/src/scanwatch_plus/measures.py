"""Withings measure type codes relevant to the ScanWatch family, and value decoding."""

from __future__ import annotations

from enum import IntEnum


class MeasureType(IntEnum):
    WEIGHT = 1
    HEART_RATE = 11
    BODY_TEMPERATURE = 71
    SKIN_TEMPERATURE = 73
    SPO2 = 54
    VO2_MAX = 123
    AFIB_ECG = 130
    QRS_INTERVAL = 135
    PR_INTERVAL = 136
    QT_INTERVAL = 137
    QTC_INTERVAL = 138
    AFIB_PPG = 139


# Types a ScanWatch can produce; requested by default during sync.
SCANWATCH_TYPES: tuple[MeasureType, ...] = (
    MeasureType.HEART_RATE,
    MeasureType.SPO2,
    MeasureType.SKIN_TEMPERATURE,
    MeasureType.BODY_TEMPERATURE,
    MeasureType.VO2_MAX,
    MeasureType.AFIB_ECG,
    MeasureType.QRS_INTERVAL,
    MeasureType.PR_INTERVAL,
    MeasureType.QT_INTERVAL,
    MeasureType.QTC_INTERVAL,
    MeasureType.AFIB_PPG,
)


def decode_value(value: int, unit: int) -> float:
    """Withings sends measures as value * 10**unit."""
    return value * (10.0 ** unit)


def type_name(code: int) -> str:
    try:
        return MeasureType(code).name.lower()
    except ValueError:
        return f"type_{code}"
