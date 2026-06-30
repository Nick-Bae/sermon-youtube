from __future__ import annotations

import re


TIME_RE = re.compile(
    r"^(?:(?P<hours>\d{1,2}):)?(?P<minutes>\d{1,2}):(?P<seconds>\d{1,2})(?:\.(?P<millis>\d{1,3}))?$"
)


def seconds_to_timestamp(total_seconds: float) -> str:
    if total_seconds < 0:
        raise ValueError("Timestamp seconds cannot be negative.")

    millis_total = int(round(total_seconds * 1000))
    hours, remainder = divmod(millis_total, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def timestamp_to_seconds(timestamp: str) -> float:
    match = TIME_RE.match(timestamp.strip())
    if not match:
        raise ValueError(f"Invalid timestamp: {timestamp!r}")

    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    millis = int((match.group("millis") or "0").ljust(3, "0"))

    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"Invalid timestamp: {timestamp!r}")

    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def normalize_timestamp(timestamp: str) -> str:
    return seconds_to_timestamp(timestamp_to_seconds(timestamp))
