"""Shared validation of household settings."""

from copy import deepcopy
import re
from urllib.parse import unquote, urlsplit

from .const import DEFAULT_SETTINGS

_BOOLEAN_KEYS = {
    key for key, value in DEFAULT_SETTINGS.items() if type(value) is bool
}
_INTEGER_LIMITS = {
    "dwell_seconds": (1, 3600),
    "cooldown_minutes": (1, 1440),
    "departure_minutes": (1, 120),
    "maximum_session_minutes": (1, 1440),
    "history_limit": (1, 365),
    "undo_hours": (1, 168),
}
_COLOR = re.compile(r"#[a-fA-F0-9]{6}")
_COLORS = frozenset({"needed", "purchased", "shopping"})


def local_dashboard_path(value):
    """Allow a same-origin absolute dashboard path, including query/fragment."""
    if not isinstance(value, str) or len(value) > 1024:
        raise ValueError("Invalid dashboard path")
    decoded = unquote(value)
    if (
        not decoded.startswith("/")
        or decoded.startswith("//")
        or "\\" in decoded
        or any(ord(character) < 32 or ord(character) == 127 for character in decoded)
    ):
        raise ValueError("Invalid dashboard path")
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/"):
        raise ValueError("Invalid dashboard path")
    return value


def validate_settings(settings):
    """Reject malformed or unsupported settings before saving."""
    if not isinstance(settings, dict) or settings.keys() != DEFAULT_SETTINGS.keys():
        raise ValueError("Invalid settings schema")
    for key in _BOOLEAN_KEYS:
        if type(settings[key]) is not bool:
            raise ValueError(f"Invalid {key}")
    for key, (minimum, maximum) in _INTEGER_LIMITS.items():
        value = settings[key]
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"Invalid {key}")
    fraction = settings["hint_fraction"]
    if type(fraction) not in (int, float) or not 0 < fraction <= 2:
        raise ValueError("Invalid hint_fraction")
    if settings["language"] not in ("is", "en", "ha"):
        raise ValueError("Invalid language")
    if settings["theme"] not in ("bubble", "mushroom", "ha"):
        raise ValueError("Invalid theme")
    local_dashboard_path(settings["dashboard_path"])
    colors = settings["colors"]
    if not isinstance(colors, dict) or not colors.keys() <= _COLORS:
        raise ValueError("Invalid colors")
    if any(not isinstance(color, str) or not _COLOR.fullmatch(color) for color in colors.values()):
        raise ValueError("Invalid color")


def merge_settings(current, changes):
    """Validate partial settings and return an independent merged result."""
    if not isinstance(changes, dict) or not changes.keys() <= DEFAULT_SETTINGS.keys():
        raise ValueError("Unknown setting")
    result = deepcopy(current)
    result.update(deepcopy(changes))
    validate_settings(result)
    return result
