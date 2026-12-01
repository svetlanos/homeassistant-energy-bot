"""Форматування часу й тривалості українською."""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_ha_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def fmt_time(dt: datetime, now: datetime | None = None) -> str:
    """«14:32» для сьогодні, «30.11 14:32» для інших днів (у локальному часі Mac)."""
    local = dt.astimezone()
    today = (now or utcnow()).astimezone().date()
    if local.date() == today:
        return local.strftime("%H:%M")
    return local.strftime("%d.%m %H:%M")


def fmt_duration(seconds: float) -> str:
    minutes = int(max(0, seconds) // 60)
    if minutes == 0:
        return "менше хвилини"
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    parts = []
    if days:
        parts.append(f"{days} д")
    if hours:
        parts.append(f"{hours} год")
    if minutes:
        parts.append(f"{minutes} хв")
    return " ".join(parts)
