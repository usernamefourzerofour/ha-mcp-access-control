"""Who may do what. Every tool asks here, when it is listed and when it is called."""

from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from .actions import can_be_chosen
from .areas import AREAS, READ_ONLY_AREAS, area_of
from .const import (
    AREA,
    CONF_ACCESS,
    CONF_ACTIONS,
    CONF_TOOLSETS,
    HIDDEN,
    LEVELS,
    READ,
    TOOLSET,
    WRITE,
)
from .limits import has_ended, limits_of, what_is_left


@dataclass(frozen=True)
class Access:
    """What one user may do."""

    levels: dict[str, str] = field(default_factory=dict)
    actions: frozenset[str] = frozenset()
    # Only the sets of tools that are not hidden: a level, or the names of the chosen tools.
    toolsets: dict[str, str | list[str]] = field(default_factory=dict)

    def can_read(self, area: str) -> bool:
        """Return True if the user may read the area."""
        return self.levels.get(area, HIDDEN) in (READ, WRITE)

    def can_write(self, area: str) -> bool:
        """Return True if the user may change things in the area."""
        return area not in READ_ONLY_AREAS and self.levels.get(area, HIDDEN) == WRITE

    @property
    def any(self) -> bool:
        """Return True if the user has access to anything."""
        return self.home or bool(self.toolsets)

    @property
    def home(self) -> bool:
        """Return True if the user may read at least one area or run a chosen action."""
        return bool(self.actions) or any(self.can_read(area) for area in AREAS)

    @property
    def everything(self) -> bool:
        """Return True if the user may read every area."""
        return all(self.can_read(area) for area in AREAS)

    def can_read_entity(self, hass: HomeAssistant, entity_id: str) -> bool:
        """Return True if the user may read the entity."""
        return self.can_read(area_of(hass, entity_id))


def _stored(entry: ConfigEntry, user_id: str, conf: str, kind: str) -> dict[str, Any]:
    """Return what is saved for a user, without the access whose time is up."""
    limits = limits_of(entry, user_id, kind)
    return {
        key: what_is_left(limits[key]) if key in limits and has_ended(limits[key]) else access
        for key, access in entry.options.get(conf, {}).get(user_id, {}).items()
    }


def levels_of(entry: ConfigEntry, user_id: str) -> dict[str, str]:
    """Return the level of every area for a user. Unknown or new ones are hidden."""
    stored = _stored(entry, user_id, CONF_ACCESS, AREA)
    return {area: level if (level := stored.get(area)) in LEVELS else HIDDEN for area in AREAS}


def actions_of(entry: ConfigEntry, user_id: str) -> frozenset[str]:
    """Return the actions that were chosen for a user."""
    stored = entry.options.get(CONF_ACTIONS, {}).get(user_id, [])
    return frozenset(action for action in stored if can_be_chosen(action))


def toolsets_of(entry: ConfigEntry, user_id: str) -> dict[str, str | list[str]]:
    """Return the sets of tools that a user has access to. All others are hidden.

    Each has a level, or the names of the tools that were chosen one by one. A tool that
    an update adds later is then hidden until it is chosen too.
    """
    stored = _stored(entry, user_id, CONF_TOOLSETS, TOOLSET)
    return {
        api_id: access
        for api_id, access in stored.items()
        if access in (READ, WRITE) or (isinstance(access, list) and access)
    }


async def async_get_access(
    hass: HomeAssistant, entry: ConfigEntry, llm_context: llm.LLMContext
) -> Access:
    """Return the access of the user behind a request.

    Administrators have no more access than others: an AI often signs in as one. A
    request without a user, such as one from a voice assistant, has none.
    """
    context = llm_context.context
    user_id = context.user_id if context else None
    user = await hass.auth.async_get_user(user_id) if user_id else None
    if user is None or not user.is_active:
        return Access()
    return Access(
        levels_of(entry, user.id), actions_of(entry, user.id), toolsets_of(entry, user.id)
    )
