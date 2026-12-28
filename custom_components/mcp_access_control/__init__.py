"""ha-mcp-access-control: choose what an AI may see and do, for each user."""

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, llm
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .areas import AUTOMATIONS, HELPERS, OTHER
from .const import AREA, CONF_ACCESS, CONF_LIMITS, DOMAIN, READ, WRITE
from .editor import Editor
from .limits import async_end_expired
from .llm_api import AccessControlAPI
from .panel import async_register_panel, async_unregister_panel
from .websocket import async_register_commands

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the websocket commands for the panel."""
    async_register_commands(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Change settings that mean something else than when they were chosen."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        # Read and write let an AI run automations. Now it can edit them as well, which an
        # administrator has to choose again.
        access = {
            user: {
                area: READ if (area, level) == (AUTOMATIONS, WRITE) else level
                for area, level in levels.items()
            }
            for user, levels in entry.options.get(CONF_ACCESS, {}).items()
        }
        options = {**entry.options, CONF_ACCESS: access} if access else entry.options
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)
    if entry.minor_version < 3:
        # Helpers were a part of everything else. Who could read them still can, just as long.
        options = dict(entry.options)
        for name in (CONF_ACCESS, CONF_LIMITS):
            changed = dict(options.get(name, {}))
            for user, stored in changed.items():
                areas = stored if name == CONF_ACCESS else stored.get(AREA, {})
                if OTHER not in areas:
                    continue
                areas = {**areas, HELPERS: areas[OTHER]}
                changed[user] = areas if name == CONF_ACCESS else {**stored, AREA: areas}
            if changed:
                options[name] = changed
        hass.config_entries.async_update_entry(entry, options=options, minor_version=3)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Register the LLM API and the panel."""
    entry.runtime_data = Editor(hass)
    await entry.runtime_data.async_load()
    entry.async_on_unload(llm.async_register_api(hass, AccessControlAPI(hass, entry)))
    # Access that ended while Home Assistant was off, and from now on.
    async_end_expired(hass, entry)
    entry.async_on_unload(
        async_track_time_interval(
            hass, callback(lambda _now: async_end_expired(hass, entry)), timedelta(minutes=1)
        )
    )
    integration = await async_get_integration(hass, DOMAIN)
    await async_register_panel(hass, str(integration.version))
    entry.async_on_unload(lambda: async_unregister_panel(hass))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the entry. What was registered is removed by async_on_unload."""
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove what was kept to undo changes."""
    await Editor(hass).async_remove()
