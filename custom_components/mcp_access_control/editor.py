"""Creates and edits automations, scripts, scenes and helpers.

Only what the editor in Home Assistant can edit can be edited here, in the same files. The
config is checked the same way before it is saved, and what it was before is kept, so that an
administrator can undo it on the page. See helpers.py for the helpers.
"""

import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy
from dataclasses import dataclass
import os
from typing import Any
import uuid

from homeassistant.components.automation.config import (
    async_validate_config_item as async_validate_automation,
)
from homeassistant.components.scene import PLATFORM_SCHEMA as SCENE_SCHEMA
from homeassistant.components.script.config import (
    async_validate_config_item as async_validate_script,
)
from homeassistant.config import AUTOMATION_CONFIG_PATH, SCENE_CONFIG_PATH, SCRIPT_CONFIG_PATH
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_dumps
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify
from homeassistant.util.file import write_utf8_file_atomic
from homeassistant.util.json import json_loads
from homeassistant.util.yaml import dump, load_yaml
import probatio

from . import helpers
from .areas import HELPER_DOMAINS
from .const import DOMAIN

MAX_CHANGES = 50
CHANGED = "It was changed in the meantime."

type Config = dict[str, Any]


async def _async_validate_scene(hass: HomeAssistant, key: str, config: Config) -> Config:
    """Check a scene. Only those of Home Assistant itself can be in the file."""
    if "platform" in config:
        raise probatio.Invalid("platform is not allowed")
    result: Config = SCENE_SCHEMA(config)
    return result


@dataclass(frozen=True)
class Kind:
    """Where one kind is saved, and how it is checked."""

    path: str
    platform: str
    name_key: str
    validate: Callable[[HomeAssistant, str, Config], Awaitable[Any]]


KINDS = {
    "automation": Kind(AUTOMATION_CONFIG_PATH, "automation", "alias", async_validate_automation),
    "script": Kind(SCRIPT_CONFIG_PATH, "script", "alias", async_validate_script),
    "scene": Kind(SCENE_CONFIG_PATH, "homeassistant", "name", _async_validate_scene),
}


def _plain(config: Config) -> Config:
    """Return the config as it is after being saved, to compare and store it."""
    result: Config = json_loads(json_dumps(config))  # type: ignore[assignment]
    return result


def _load(path: str, kind: str) -> Any:
    """Read the file: scripts by their name, the others as a list."""
    empty: Any = {} if kind == "script" else []
    data = (load_yaml(path) if os.path.isfile(path) else None) or empty
    if not isinstance(data, type(empty)):
        raise HomeAssistantError(f"{os.path.basename(path)} is not in the expected format.")
    return data


def _find(data: Any, key: str) -> Config | None:
    """Return the config with this key."""
    if isinstance(data, dict):
        found = data.get(key)
    else:
        found = next((item for item in data if str(item.get("id")) == key), None)
    if found is None:
        return None
    return {name: value for name, value in found.items() if name != "id"}


def _replace(path: str, kind: str, key: str, before: Config | None, after: Config | None) -> None:
    """Change one item in the file, if it still is as expected. None means that it is not there."""
    data = _load(path, kind)
    current = _find(data, key)
    if (None if current is None else _plain(current)) != before:
        raise HomeAssistantError(CHANGED)
    if isinstance(data, dict):
        if after is None:
            del data[key]
        else:
            data[key] = after
    else:
        index = next((i for i, item in enumerate(data) if str(item.get("id")) == key), len(data))
        data[index : index + 1] = [] if after is None else [{"id": key, **after}]
    # Made before the file is opened, so that an error leaves the file as it was.
    contents = dump(data)
    write_utf8_file_atomic(path, contents)


class Editor:
    """Edits, and remembers what it changed."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the editor."""
        self.hass = hass
        self._store: Store[list[dict[str, Any]]] = Store(hass, 1, f"{DOMAIN}.changes")
        self._lock = asyncio.Lock()
        self.changes: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        """Load the changes."""
        self.changes = await self._store.async_load() or []

    async def async_remove(self) -> None:
        """Remove the changes."""
        await self._store.async_remove()

    def _entity_id(self, kind: str, key: str) -> str | None:
        return er.async_get(self.hass).async_get_entity_id(kind, KINDS[kind].platform, key)

    async def _async_write(
        self, kind: str, key: str, before: Config | None, after: Config | None
    ) -> None:
        """Save one item, and let Home Assistant load it."""
        if not self.hass.services.has_service(kind, "reload"):
            raise HomeAssistantError(f"Home Assistant has not loaded {kind}s.")
        path = self.hass.config.path(KINDS[kind].path)
        await self.hass.async_add_executor_job(_replace, path, kind, key, before, after)
        if after is None and (entity_id := self._entity_id(kind, key)):
            er.async_get(self.hass).async_remove(entity_id)
        data = {"id": key} if kind == "automation" else {}
        await self.hass.services.async_call(kind, "reload", data, blocking=True)

    async def async_save(
        self, kind: str, entity_id: str | None, config: Config, user_id: str
    ) -> str:
        """Create an item, or replace the config of an existing one. Return its entity ID."""
        about = KINDS[kind]
        config = _plain({name: value for name, value in config.items() if name != "id"})
        name = config.get(about.name_key)
        if not isinstance(name, str) or not name.strip():
            raise HomeAssistantError(f"The config must have a name in '{about.name_key}'.")
        async with self._lock:
            before: Config | None = None
            if entity_id is not None:
                registered = er.async_get(self.hass).async_get(entity_id)
                key = registered.unique_id if registered else ""
                path = self.hass.config.path(about.path)
                if registered and registered.platform == about.platform:
                    data = await self.hass.async_add_executor_job(_load, path, kind)
                    before = _find(data, key)
                if before is None:
                    raise HomeAssistantError(
                        f"{entity_id} cannot be edited here. It does not exist, or it was not "
                        f"made in the editor of Home Assistant."
                    )
                before = _plain(before)
            elif kind == "script":
                key = slugify(name)
                if self.hass.states.get(f"script.{key}") or self._entity_id(kind, key):
                    raise HomeAssistantError(f"There already is a script with the ID {key}.")
            else:
                key = uuid.uuid4().hex
            try:
                # It can change what it checks.
                checked = await about.validate(self.hass, key, deepcopy(config))
            except probatio.Invalid as err:
                raise HomeAssistantError(f"Not saved. The config is not valid: {err}") from err
            if checked is None:
                raise HomeAssistantError("Not saved. The config is not valid.")

            await self._async_write(kind, key, before, config)
            saved_as = self._entity_id(kind, key)
            if before is None and (saved_as is None or self.hass.states.get(saved_as) is None):
                await self._async_write(kind, key, config, None)
                raise HomeAssistantError(
                    f"Not saved. Home Assistant does not load {about.path}, so "
                    f"configuration.yaml has to include it first."
                )
            await self._async_remember(user_id, kind, key, name, before, config)
        return saved_as or entity_id or ""

    async def async_save_helper(
        self, kind: str, entity_id: str | None, config: Config, user_id: str
    ) -> str:
        """Create a helper, or replace the config of an existing one. Return its entity ID."""
        async with self._lock:
            key: str | None = None
            before: Config | None = None
            if entity_id is not None:
                kind, key, found = helpers.find(self.hass, entity_id)
                before = _plain(found)
            config = {name: value for name, value in config.items() if name != "id"}
            key = await helpers.async_write(self.hass, kind, key, config)
            after = _plain(helpers.get_config(self.hass, kind, key) or {})
            await self._async_remember(user_id, kind, key, after["name"], before, after)
        registry = er.async_get(self.hass)
        return registry.async_get_entity_id(kind, kind, key) or entity_id or ""

    async def _async_remember(
        self,
        user_id: str,
        kind: str,
        key: str,
        name: str,
        before: Config | None,
        after: Config,
    ) -> None:
        """Keep a change, so that it can be undone."""
        change = {
            "id": uuid.uuid4().hex,
            "time": dt_util.utcnow().timestamp(),
            "user": user_id,
            "kind": kind,
            "key": key,
            "name": name,
            "before": before,
            "after": after,
        }
        self.changes = [change, *self.changes][:MAX_CHANGES]
        await self._store.async_save(self.changes)

    async def _async_undo_helper(
        self, kind: str, key: str, before: Config | None, after: Config
    ) -> None:
        """Put back the config of a helper, or delete it, if it still is as it was saved."""
        current = helpers.get_config(self.hass, kind, key)
        if current is None or _plain(current) != after:
            raise HomeAssistantError(CHANGED)
        if before is None:
            await helpers.async_delete(self.hass, kind, key)
        else:
            await helpers.async_write(self.hass, kind, key, before)

    async def async_undo(self, change_id: str) -> None:
        """Put back what was there before a change, or remove what it created."""
        async with self._lock:
            change = next((item for item in self.changes if item["id"] == change_id), None)
            if change is None:
                raise HomeAssistantError("This change is not known.")
            kind, key, before, after = (change[k] for k in ("kind", "key", "before", "after"))
            if kind in HELPER_DOMAINS:
                await self._async_undo_helper(kind, key, before, after)
            else:
                await self._async_write(kind, key, after, before)
            self.changes = [item for item in self.changes if item is not change]
            await self._store.async_save(self.changes)
