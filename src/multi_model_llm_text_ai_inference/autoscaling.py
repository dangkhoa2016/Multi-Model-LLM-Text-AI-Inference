"""Validated deployment-only container limits, independent of model logic."""
import os


def container_limits(component: str) -> dict[str, int]:
    prefix = f"LLM_TEXT_{component}_"
    try:
        minimum = int(os.getenv(prefix + "MIN_CONTAINERS", "0"))
        maximum = int(os.getenv(prefix + "MAX_CONTAINERS", "1"))
    except ValueError:
        raise ValueError("Invalid container scaling configuration") from None
    if not 0 <= minimum <= maximum or not 1 <= maximum <= 100:
        raise ValueError("Invalid container scaling configuration")
    return {"min_containers": minimum, "max_containers": maximum}


def positive_int(component: str, field: str, default: int, maximum: int) -> int:
    try:
        value = int(os.getenv(f"LLM_TEXT_{component}_{field}", str(default)))
    except ValueError:
        raise ValueError("Invalid deployment setting: " + field) from None
    if not 1 <= value <= maximum:
        raise ValueError("Invalid deployment setting: " + field)
    return value


def cpu_count(component: str, default: float) -> float:
    import math

    try:
        value = float(os.getenv(f"LLM_TEXT_{component}_CPU", str(default)))
    except ValueError:
        raise ValueError("Invalid deployment CPU count") from None
    if not math.isfinite(value) or not 0.125 <= value <= 128:
        raise ValueError("Invalid deployment CPU count")
    return value


def gpu_type(component: str) -> str:
    import re

    value = os.getenv(f"LLM_TEXT_{component}_GPU", "L40S")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", value):
        raise ValueError("Invalid single-GPU type")
    return value
