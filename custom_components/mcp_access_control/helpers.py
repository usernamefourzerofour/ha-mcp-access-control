"""The helpers that Home Assistant saves itself, such as a toggle or a number.

Each of them has the same kind of collection, behind the commands of the page for helpers in
Home Assistant. It is the only place where the collection can be reached, so it is looked up
there. The collection checks what is saved.
"""

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.collection import StorageCollectionWebsocket
import probatio

from .areas import HELPER_DOMAINS

type Config = dict[str, Any]


def _commands(hass: HomeAssistant, kind: str) -> StorageCollectionWebsocket[Any]:
    """Return the commands of a kind of helper."""
    handler = hass.data.get(websocket_api.DOMAIN, {}).get(f"{kind}/list", (None,))[0]
    commands = getattr(handler, "__self__", None)
    if kind not in HELPER_DOMAINS or not isinstance(commands, StorageCollectionWebsocket):
        raise HomeAssistantError(f"Helpers of the type {kind} are not available.")
    return commands


def get_config(hass: HomeAssistant, kind: str, key: str) -> Config | None:
    """Return the config of a helper, or None if it is not there."""
    item = _commands(hass, kind).storage_collection.data.get(key)
    return None if item is None else {name: item[name] for name in item if name != "id"}


def find(hass: HomeAssistant, entity_id: str) -> tuple[str, str, Config]:
    """Return the kind, key and config of a helper that can be edited."""
    kind = entity_id.partition(".")[0]
    entry = er.async_get(hass).async_get(entity_id)
    if entry and entry.platform == kind and kind in HELPER_DOMAINS:
        config = get_config(hass, kind, entry.unique_id)
        if config is not None:
            return kind, entry.unique_id, config
    raise HomeAssistantError(
        f"{entity_id} is not a helper with a config here. It does not exist, or it was not made on "
        f"the page for helpers in Home Assistant."
    )


async def async_write(hass: HomeAssistant, kind: str, key: str | None, config: Config) -> str:
    """Create a helper, or replace the config of the one with this key. Return its key."""
    commands = _commands(hass, kind)
    try:
        # The page for helpers checks it the same way, before the collection does.
        schema = commands.create_schema if key is None else commands.update_schema
        checked = probatio.Schema(schema)(config)
        if key is None:
            item = await commands.storage_collection.async_create_item(checked)
            return str(item["id"])
        await commands.storage_collection.async_update_item(key, checked)
    except (probatio.Invalid, ValueError) as err:
        raise HomeAssistantError(f"Not saved. The config is not valid: {err}") from err
    return key


async def async_delete(hass: HomeAssistant, kind: str, key: str) -> None:
    """Delete a helper. Only used to undo that it was created."""
    await _commands(hass, kind).storage_collection.async_delete_item(key)
