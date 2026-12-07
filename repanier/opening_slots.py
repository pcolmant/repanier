from datetime import datetime, timedelta, timezone as dt_timezone

from django.utils import timezone

# Opening-mail batch slots, local time (settings.TIME_ZONE = Europe/Brussels).
SLOT_HOURS = (8, 17)


def next_slot_occurrences(now=None):
    """Return the two next slot occurrences (8h and 17h local), sorted by
    real datetime — e.g. at 10h: 17h today then 8h tomorrow; at 19h: 8h
    tomorrow then 17h tomorrow."""
    if now is None:
        now = timezone.localtime()
    elif timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    now = timezone.localtime(now)
    occurrences = []
    for hour in SLOT_HOURS:
        candidate = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        occurrences.append(candidate)
    occurrences.sort()
    return occurrences


def parse_slot(value):
    """Parse an ISO datetime coming from the confirm form (UTC). Returns an
    aware datetime, or None if malformed."""
    if not value:
        return None
    try:
        slot = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None
    if timezone.is_naive(slot):
        slot = timezone.make_aware(slot, dt_timezone.utc)
    return slot


def is_valid_slot(slot, now=None):
    """A slot is valid only if it is one of the two next occurrences — the
    value posted by the browser is never trusted as-is."""
    if slot is None:
        return False
    return slot in next_slot_occurrences(now)
