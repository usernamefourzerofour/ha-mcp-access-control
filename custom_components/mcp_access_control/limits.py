"""Time limits: access that ends by itself.

A limit says when the access ends and what is left after that. It is checked on every
request, so it ends on time even if nothing else runs. async_end_expired then makes the
end permanent, so that a clock that is wrong after a restart cannot open the access again.
"""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import (
    AREA,
    CONF_ACCESS,
    CONF_LIMITS,
    CONF_TOOLSETS,
    HIDDEN,
    READ,
    TOOLSET,
)

_STORED_IN = {AREA: CONF_ACCESS, TOOLSET: CONF_TOOLSETS}


def limits_of(entry: ConfigEntry, user_id: str, kind: str) -> dict[str, dict[str, Any]]:
    """Return the time limits of a user, by area or set of tools."""
    return entry.options.get(CONF_LIMITS, {}).get(user_id, {}).get(kind, {})


def has_ended(limit: dict[str, Any]) -> bool:
    """Return True if the time is up. A limit that cannot be read has ended."""
    until = limit.get("until")
    return not isinstance(until, (int, float)) or until <= dt_util.utcnow().timestamp()


def what_is_left(limit: dict[str, Any]) -> str:
    """Return the level after the limit."""
    return READ if limit.get("then") == READ else HIDDEN


def limits_with(
    entry: ConfigEntry, user_id: str, kind: str, key: str, limit: dict[str, Any] | None
) -> dict[str, Any]:
    """Return all time limits after one is set, or removed with None."""
    limits = entry.options.get(CONF_LIMITS, {})
    mine = limits.get(user_id, {})
    of_kind = {k: v for k, v in mine.get(kind, {}).items() if k != key}
    if limit is not None:
        of_kind[key] = limit
    return {**limits, user_id: {**mine, kind: of_kind}}


@callback
def async_end_expired(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Replace the access whose time is up with what is left."""
    options: dict[str, Any] = dict(entry.options)
    for user_id, kinds in entry.options.get(CONF_LIMITS, {}).items():
        for kind, limits in kinds.items():
            ended = {key: what_is_left(limit) for key, limit in limits.items() if has_ended(limit)}
            if not ended or kind not in _STORED_IN:
                continue
            stored = options.get(_STORED_IN[kind], {})
            options[_STORED_IN[kind]] = {
                **stored,
                user_id: {**stored.get(user_id, {}), **ended},
            }
            all_limits = options[CONF_LIMITS]
            options[CONF_LIMITS] = {
                **all_limits,
                user_id: {
                    **all_limits[user_id],
                    kind: {key: limit for key, limit in limits.items() if key not in ended},
                },
            }
    if options != entry.options:
        hass.config_entries.async_update_entry(entry, options=options)
