"""The tools of this integration."""

from collections.abc import Callable
from operator import attrgetter
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    HomeAssistant,
    State,
    SupportsResponse,
    split_entity_id,
    valid_entity_id,
)
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import entity_registry as er, llm
from homeassistant.helpers.json import json_dumps
from homeassistant.helpers.template import is_template_string
from homeassistant.util import dt as dt_util
from homeassistant.util.json import JsonObjectType, JsonValueType, json_loads
import probatio
import voluptuous as vol

from . import helpers
from .access import Access, async_get_access
from .actions import async_describe
from .areas import (
    ACTIONS,
    AUTOMATIONS,
    CALENDARS,
    DEVICES,
    ENTITY_FIELDS,
    HELPER_DOMAINS,
    HELPERS,
    LISTS,
    MEDIA,
    SECURITY,
    area_of,
)
from .const import CONF_INSTRUCTIONS, DOMAIN, PREFIX
from .editor import KINDS

DEFAULT_LIMIT = 100
MAX_LIMIT = 500

# These hold a token that opens the camera or picture without signing in.
HIDDEN_ATTRIBUTES = frozenset({"access_token", "entity_picture", "entity_picture_local"})

_READS = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)
_WRITES = llm.ToolAnnotations(read_only=False, destructive=True, idempotent=False, open_world=False)

_TEXT = probatio.All(str, probatio.Strip, probatio.NonEmpty())


class ToolError(Exception):
    """The tool cannot do what was asked. The message is for the AI."""


class AccessTool(llm.Tool):
    """A tool that checks the access of the user before it does anything."""

    integration = DOMAIN
    annotations = _READS

    def __init__(self, entry: ConfigEntry) -> None:
        """Initialize the tool."""
        self.entry = entry

    @staticmethod
    def is_allowed(access: Access) -> bool:
        """Return True if the user may use the tool."""
        raise NotImplementedError

    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        """Do what the tool does."""
        raise NotImplementedError

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        """Check the access as it is now, and run the tool."""
        access = await async_get_access(hass, self.entry, llm_context)
        if not self.is_allowed(access):
            return llm.ToolResult(data={"error": "The user has not given access."}, error=True)
        try:
            args = self.parameters(tool_input.tool_args)
            return llm.ToolResult(data=await self.async_run(hass, args, access, llm_context))
        except (ToolError, HomeAssistantError, probatio.Invalid) as err:
            message = str(err) or type(err).__name__
            return llm.ToolResult(data={"error": message}, error=True)


def _json_value(value: Any) -> JsonValueType:
    """Return an attribute value as plain JSON, or as text if that is not possible."""
    try:
        return json_loads(json_dumps(value))
    except TypeError, ValueError:
        return str(value)


def _state_as_json(state: State, include_attributes: bool) -> JsonObjectType:
    """Return the state as plain JSON."""
    result: JsonObjectType = {
        "entity_id": state.entity_id,
        "name": state.name,
        "state": state.state,
    }
    if include_attributes:
        result["last_changed"] = dt_util.as_local(state.last_changed).isoformat()
        result["last_updated"] = dt_util.as_local(state.last_updated).isoformat()
        result["attributes"] = {
            key: _json_value(value)
            for key, value in state.attributes.items()
            if key not in HIDDEN_ATTRIBUTES
        }
    elif unit := state.attributes.get("unit_of_measurement"):
        result["unit_of_measurement"] = str(unit)
    return result


class GetInstructionsTool(AccessTool):
    """Read what the user wrote to the AI."""

    name = f"{PREFIX}__get_instructions"
    title = "Get instructions"
    description = "Read the user's standing instructions for this home. Call this first."
    parameters = probatio.Schema({})

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.any

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        return {"instructions": self.entry.options.get(CONF_INSTRUCTIONS, "")}


class GetStatesTool(AccessTool):
    """Look up the current state of entities."""

    name = f"{PREFIX}__get_states"
    title = "Get states"
    description = (
        "Get the current state of entities, sorted by entity ID. Covers the entities the user "
        "has given access to. Give entity_id for specific entities with their attributes, or "
        "find entities with domain and contains."
    )
    parameters = probatio.Schema(
        {
            probatio.Optional(
                "entity_id", description="Entity IDs to look up, e.g. ['sensor.outdoor']."
            ): probatio.All([str], probatio.Length(min=1)),
            probatio.Optional(
                "domain", description="Only entities of this domain, e.g. 'light'."
            ): str,
            probatio.Optional(
                "contains", description="Only entities with this text in the entity ID or name."
            ): str,
            probatio.Optional(
                "include_attributes",
                description="Also return attributes and times (default: only with entity_id).",
            ): bool,
            probatio.Optional(
                "limit", description="Most entities to return.", default=DEFAULT_LIMIT
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=MAX_LIMIT)),
            probatio.Optional(
                "offset",
                description="Entities to skip. Use the next_offset of the previous result.",
                default=0,
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=0)),
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.home

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        entity_ids = {entity_id.strip().lower() for entity_id in args.get("entity_id", [])}
        domain = args.get("domain", "").strip().lower()
        contains = args.get("contains", "").strip().casefold()
        include_attributes = args.get("include_attributes", bool(entity_ids))

        matches = [
            state
            for state in sorted(hass.states.async_all(), key=attrgetter("entity_id"))
            if (not entity_ids or state.entity_id in entity_ids)
            and (not domain or state.domain == domain)
            and (not contains or contains in state.entity_id or contains in state.name.casefold())
            and access.can_read_entity(hass, state.entity_id)
        ]
        end = args["offset"] + args["limit"]
        data: JsonObjectType = {
            "states": [
                _state_as_json(state, include_attributes) for state in matches[args["offset"] : end]
            ],
            "total": len(matches),
        }
        if end < len(matches):
            data["next_offset"] = end
        # A hidden entity looks the same as one that does not exist.
        found = {state.entity_id for state in matches}
        if missing := sorted(entity_ids - found):
            data["not_found"] = list[JsonValueType](missing)
        return data


def _find(hass: HomeAssistant, domain: str, area: str, name: str) -> State:
    """Return the entity of a domain with this entity ID or name."""
    states = [s for s in hass.states.async_all(domain) if area_of(hass, s.entity_id) == area]
    wanted = name.strip().casefold()
    found = [s for s in states if s.entity_id == wanted] or [
        s for s in states if s.name.casefold() == wanted
    ]
    if len(found) == 1:
        return found[0]
    names = ", ".join(sorted(f"{s.name} ({s.entity_id})" for s in found or states)) or "none"
    problem = "Several have this name, use the entity ID" if found else f"'{name}' was not found"
    raise ToolError(f"{problem}. Available: {names}.")


async def _async_get_items(
    hass: HomeAssistant, entity_id: str, context: llm.LLMContext
) -> list[dict[str, Any]]:
    """Return all items on a to-do list."""
    response = await hass.services.async_call(
        "todo",
        "get_items",
        {"entity_id": entity_id, "status": ["needs_action", "completed"]},
        blocking=True,
        context=context.context,
        return_response=True,
    )
    return response[entity_id]["items"]


class GetListItemsTool(AccessTool):
    """Read to-do lists."""

    name = f"{PREFIX}__get_list_items"
    title = "Get list items"
    description = (
        "Read the items on a to-do or shopping list. Without a list, it reads all of them, "
        "which is also how to find the names of the lists."
    )
    parameters = probatio.Schema(
        {
            probatio.Optional("list", description="Name or entity ID of the list."): _TEXT,
            probatio.Optional(
                "status", description="Which items to return.", default="needs_action"
            ): probatio.In(["needs_action", "completed", "all"]),
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_read(LISTS)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        if "list" in args:
            states = [_find(hass, "todo", LISTS, args["list"])]
        else:
            states = sorted(hass.states.async_all("todo"), key=attrgetter("entity_id"))
        lists: list[JsonValueType] = []
        for state in states:
            result: JsonObjectType = {"entity_id": state.entity_id, "name": state.name}
            lists.append(result)
            # One list that is offline should not hide the others.
            if state.state == "unavailable":
                result["error"] = "The list is unavailable."
                continue
            result["items"] = [
                item
                for item in await _async_get_items(hass, state.entity_id, context)
                if args["status"] in ("all", item.get("status"))
            ]
        return {"lists": lists}


_CHANGES = ("add", "complete", "reopen", "update", "remove")


class ChangeListTool(AccessTool):
    """Change the items on a to-do list."""

    name = f"{PREFIX}__change_list"
    title = "Change a list"
    description = (
        "Add, complete, reopen, update or remove items on a to-do or shopping list. Read the "
        f"list first with {PREFIX}__get_list_items, so that you do not add what is already "
        "there. Only complete or remove what the user asks for."
    )
    annotations = _WRITES
    parameters = probatio.Schema(
        {
            probatio.Required("list", description="Name or entity ID of the list."): _TEXT,
            probatio.Required("change", description="What to do."): probatio.In(list(_CHANGES)),
            probatio.Required(
                "items", description="The text of each item, or its uid if two have the same text."
            ): probatio.All([_TEXT], probatio.Length(min=1, max=100)),
            probatio.Optional("rename", description="New text, for update with one item."): _TEXT,
            probatio.Optional(
                "due", description="Due date (2026-01-31) or time (2026-01-31T18:00:00)."
            ): _TEXT,
            probatio.Optional("description", description="A longer text on the item."): str,
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(LISTS)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        change = args["change"]
        entity_id = _find(hass, "todo", LISTS, args["list"]).entity_id
        details: dict[str, Any] = {}
        if "due" in args:
            details["due_datetime" if "T" in args["due"] else "due_date"] = args["due"]
        if "description" in args:
            details["description"] = args["description"]
        if details and change not in ("add", "update"):
            raise ToolError("due and description can only be used with add and update.")
        if "rename" in args and (change != "update" or len(args["items"]) != 1):
            raise ToolError("rename can only be used with update and one item.")
        if change == "update" and not details and "rename" not in args:
            raise ToolError("Give rename, due or description to update.")

        async def call(service: str, data: dict[str, Any]) -> None:
            await hass.services.async_call(
                "todo",
                service,
                {**data, "entity_id": entity_id},
                blocking=True,
                context=context.context,
            )

        if change == "add":
            for item in args["items"]:
                await call("add_item", {**details, "item": item})
        else:
            items = await _async_get_items(hass, entity_id, context)
            # Find all of them before changing the first, so that a typing error changes nothing.
            found = [_find_item(items, item, change) for item in args["items"]]
            if change == "remove":
                await call("remove_item", {"item": list(dict.fromkeys(found))})
            for item in found if change != "remove" else ():
                data = dict(details)
                if "rename" in args:
                    data["rename"] = args["rename"]
                if change != "update":
                    data["status"] = "completed" if change == "complete" else "needs_action"
                await call("update_item", {**data, "item": item})
        return {
            "success": True,
            "open_items": [
                item["summary"]
                for item in await _async_get_items(hass, entity_id, context)
                if item.get("status") == "needs_action"
            ],
        }


def _find_item(items: list[dict[str, Any]], wanted: str, change: str) -> str:
    """Return the uid of an item, or its text if the list has no uids."""
    found = [item for item in items if item.get("uid") == wanted] or [
        item for item in items if item["summary"].strip().casefold() == wanted.casefold()
    ]
    # Shopping lists often have the same item both open and completed.
    status = "completed" if change == "reopen" else "needs_action"
    found = [item for item in found if item.get("status") == status] or (
        found if change in ("remove", "update") else []
    )
    if not found:
        raise ToolError(f"No item '{wanted}' to {change}. Nothing was changed.")
    return found[0].get("uid") or found[0]["summary"]


class GetEventsTool(AccessTool):
    """Read calendars."""

    name = f"{PREFIX}__get_events"
    title = "Get calendar events"
    description = (
        "Read the events in a period from one calendar, or from all calendars. "
        "The end of an event is exclusive: an all-day event ends the day after."
    )
    parameters = probatio.Schema(
        {
            probatio.Optional("calendar", description="Name or entity ID of the calendar."): _TEXT,
            probatio.Optional(
                "start", description="Start as an ISO 8601 date or time (default: now)."
            ): _TEXT,
            probatio.Optional("days", description="Length of the period.", default=7): probatio.All(
                probatio.Coerce(int), probatio.Range(min=1, max=366)
            ),
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_read(CALENDARS)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        if "calendar" in args:
            states = [_find(hass, "calendar", CALENDARS, args["calendar"])]
        else:
            states = sorted(hass.states.async_all("calendar"), key=attrgetter("entity_id"))
        start = dt_util.parse_datetime(args["start"]) if "start" in args else dt_util.now()
        if start is None and (day := dt_util.parse_date(args["start"])):
            start = dt_util.start_of_local_day(day)
        if start is None:
            raise ToolError("start is not a date or time.")
        calendars: list[JsonValueType] = []
        for state in states:
            result: JsonObjectType = {"entity_id": state.entity_id, "name": state.name}
            calendars.append(result)
            if state.state == "unavailable":
                result["error"] = "The calendar is unavailable."
                continue
            response = await hass.services.async_call(
                "calendar",
                "get_events",
                {
                    "entity_id": state.entity_id,
                    "start_date_time": start.isoformat(),
                    "duration": {"days": args["days"]},
                },
                blocking=True,
                context=context.context,
                return_response=True,
            )
            result["events"] = response[state.entity_id]["events"]
        return {"calendars": calendars}


class CreateEventTool(AccessTool):
    """Add an event to a calendar."""

    name = f"{PREFIX}__create_event"
    title = "Create a calendar event"
    description = (
        "Add an event to a calendar. Use dates for an all-day event and times for other events. "
        "The end is exclusive: an all-day event on one day ends the day after."
    )
    annotations = llm.ToolAnnotations(
        read_only=False, destructive=False, idempotent=False, open_world=False
    )
    parameters = probatio.Schema(
        {
            probatio.Required("calendar", description="Name or entity ID of the calendar."): _TEXT,
            probatio.Required("summary", description="The title of the event."): _TEXT,
            probatio.Required("start", description="2026-01-31 or 2026-01-31T18:00:00."): _TEXT,
            probatio.Required("end", description="2026-02-01 or 2026-01-31T19:00:00."): _TEXT,
            probatio.Optional("description"): str,
            probatio.Optional("location"): str,
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(CALENDARS)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        entity_id = _find(hass, "calendar", CALENDARS, args["calendar"]).entity_id
        if ("T" in args["start"]) != ("T" in args["end"]):
            raise ToolError("start and end must both be dates or both be times.")
        kind = "date_time" if "T" in args["start"] else "date"
        await hass.services.async_call(
            "calendar",
            "create_event",
            {
                "entity_id": entity_id,
                f"start_{kind}": args["start"],
                f"end_{kind}": args["end"],
                **{key: args[key] for key in ("summary", "description", "location") if key in args},
            },
            blocking=True,
            context=context.context,
        )
        return {"success": True}


class ControlTool(AccessTool):
    """Run one of the listed actions of an area."""

    annotations = _WRITES
    area: str

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Build the description and parameters from the list of actions."""
        super().__init_subclass__(**kwargs)
        actions = ACTIONS[cls.area]
        fields = "; ".join(f"{name}: {', '.join(keys)}" for name, keys in actions.items() if keys)
        cls.parameters = probatio.Schema(
            {
                probatio.Required("action", description="What to do."): probatio.In(list(actions)),
                probatio.Required(
                    "entity_id",
                    description=f"Entity IDs to act on. {PREFIX}__get_states finds them.",
                ): probatio.All([str], probatio.Length(min=1, max=100)),
                probatio.Optional(
                    "data", description=f"Fields of the action. Possible fields: {fields}."
                ): dict,
            }
        )

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        action = args["action"]
        domain, service = action.split(".")
        data = args.get("data", {})
        allowed = ACTIONS[self.area][action]
        if unknown := sorted(str(key) for key in data if key not in allowed):
            raise ToolError(
                f"{action} does not take {', '.join(unknown)}. "
                f"Possible fields: {', '.join(allowed) or 'none'}."
            )
        entity_ids = [entity_id.strip().lower() for entity_id in args["entity_id"]]
        for entity_id in entity_ids:
            self._check(hass, entity_id, domain)
        for field in ENTITY_FIELDS:
            if field in data:
                others = data[field] if isinstance(data[field], list) else [data[field]]
                for entity_id in others:
                    self._check(hass, str(entity_id), domain)
        await hass.services.async_call(
            domain,
            service,
            {**data, "entity_id": entity_ids},
            blocking=True,
            context=context.context,
        )
        states = [hass.states.get(entity_id) for entity_id in entity_ids]
        return {
            "success": True,
            "states": {state.entity_id: state.state for state in states if state},
        }

    def _check(self, hass: HomeAssistant, entity_id: str, domain: str) -> None:
        """Raise unless the entity exists and belongs to both the action and the area."""
        # Also refuses "all" and anything else that is not one entity.
        if (
            not entity_id.startswith(f"{domain}.")
            or hass.states.get(entity_id) is None
            or area_of(hass, entity_id) != self.area
        ):
            raise ToolError(
                f"{self.name} cannot use '{entity_id}' for this. Nothing was changed. "
                f"Use a {domain} entity from {PREFIX}__get_states."
            )


class ControlDevicesTool(ControlTool):
    """Control lights, plugs, climate and blinds."""

    area = DEVICES
    name = f"{PREFIX}__control_devices"
    title = "Control devices"
    description = "Control lights, plugs, heating, fans, blinds, vacuum cleaners and mowers."

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(DEVICES)


class ControlMediaTool(ControlTool):
    """Control media players."""

    area = MEDIA
    name = f"{PREFIX}__control_media"
    title = "Control media players"
    description = "Play, pause, change the volume and more on speakers and TVs."

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(MEDIA)


class ControlSecurityTool(ControlTool):
    """Control locks, alarms and gates."""

    area = SECURITY
    name = f"{PREFIX}__control_security"
    title = "Control locks, alarms and gates"
    description = (
        "Control locks, alarms, doors, gates, valves and sirens. This affects the safety of the "
        "home: only use it when the user asks for exactly this, and never guess a code."
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(SECURITY)


class RunAutomationTool(ControlTool):
    """Run automations, scripts and scenes."""

    area = AUTOMATIONS
    name = f"{PREFIX}__run_automation"
    title = "Run automations, scripts and scenes"
    description = (
        "Run an automation, script or scene, or stop a script. Check what "
        "it does before you run it. automation.trigger skips the conditions unless "
        "skip_condition is false."
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(AUTOMATIONS)


class SaveAutomationTool(AccessTool):
    """Create and edit automations, scripts and scenes."""

    name = f"{PREFIX}__save_automation"
    title = "Create or edit an automation, script or scene"
    description = (
        "Create an automation, script or scene, or edit one that was made in the editor of Home "
        "Assistant. It takes effect at once, and cannot delete. Tell the user what it will do and "
        "get a yes before you save. To edit, first read the config with "
        f"{PREFIX}__automation__get_config, {PREFIX}__script__get_config or "
        f"{PREFIX}__scene__get_config, and send all of it back with your changes: what you leave "
        "out is removed. An automation has alias, description, triggers, conditions, actions and "
        "mode. A script has alias, description, fields, sequence and mode. A scene has name and "
        "entities, with the state of each entity ID."
    )
    annotations = _WRITES
    parameters = probatio.Schema(
        {
            probatio.Required("kind", description="What it is."): probatio.In(tuple(KINDS)),
            probatio.Optional(
                "entity_id", description="The one to edit. Leave it out to create a new one."
            ): _TEXT,
            probatio.Required("config", description="The whole config, as in YAML."): dict,
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(AUTOMATIONS)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        kind, entity_id = args["kind"], args.get("entity_id")
        if entity_id is not None and not entity_id.startswith(f"{kind}."):
            raise ToolError(f"{entity_id} is not the entity ID of a {kind}.")
        assert context.context and context.context.user_id
        saved = await self.entry.runtime_data.async_save(
            kind, entity_id, args["config"], context.context.user_id
        )
        return {"saved": saved, "created": entity_id is None}


class GetHelperConfigTool(AccessTool):
    """Read how a helper is set up."""

    name = f"{PREFIX}__get_helper_config"
    title = "Get the config of a helper"
    description = (
        "Get how a helper is set up, such as the options of a dropdown or the times of a schedule. "
        f"{PREFIX}__get_states gives its value."
    )
    parameters = probatio.Schema(
        {probatio.Required("entity_id", description="The entity ID of the helper."): _TEXT}
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_read(HELPERS)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        _kind, _key, config = helpers.find(hass, args["entity_id"])
        return {"entity_id": args["entity_id"], "config": _json_value(config)}


class ControlHelpersTool(ControlTool):
    """Change the value of helpers."""

    area = HELPERS
    name = f"{PREFIX}__control_helpers"
    title = "Change the value of helpers"
    description = (
        "Change the value of helpers: toggles, numbers, texts, dropdowns, dates and times, "
        "buttons, counters and timers. Automations can react to it."
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(HELPERS)


class SaveHelperTool(AccessTool):
    """Create and edit helpers."""

    name = f"{PREFIX}__save_helper"
    title = "Create or edit a helper"
    description = (
        "Create a helper, or edit how one is set up. It cannot delete. To change only the value, "
        f"use {PREFIX}__control_helpers. Tell the user what you will save and get a yes first. To "
        f"edit, first read the config with {PREFIX}__get_helper_config, and send all of it back "
        "with your changes: what you leave out is removed. All have a name and can have an icon. "
        "The rest, by kind: input_number: min, max, step, mode (slider or box), "
        "unit_of_measurement; input_text: min, max, pattern; input_select: options; "
        "input_datetime: has_date, has_time; counter: initial, step, minimum, maximum; timer: "
        "duration (HH:MM:SS), restore; schedule: monday to sunday, each a list of from and to."
    )
    annotations = _WRITES
    parameters = probatio.Schema(
        {
            probatio.Required("kind", description="The type."): probatio.In(HELPER_DOMAINS),
            probatio.Optional(
                "entity_id", description="The one to edit. Leave it out to create a new one."
            ): _TEXT,
            probatio.Required("config", description="The whole config."): dict,
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return access.can_write(HELPERS)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        kind, entity_id = args["kind"], args.get("entity_id")
        if entity_id is not None and not entity_id.startswith(f"{kind}."):
            raise ToolError(f"{entity_id} is not the entity ID of a {kind}.")
        assert context.context and context.context.user_id
        saved = await self.entry.runtime_data.async_save_helper(
            kind, entity_id, args["config"], context.context.user_id
        )
        return {"saved": saved, "created": entity_id is None}


class ListActionsTool(AccessTool):
    """List the actions that were chosen by name."""

    name = f"{PREFIX}__list_actions"
    title = "List actions"
    description = (
        f"List the extra Home Assistant actions that {PREFIX}__call_action can run for this user, "
        "with their fields."
    )
    parameters = probatio.Schema({})

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return bool(access.actions)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        return {"actions": list[JsonValueType](await async_describe(hass, access.actions))}


def _named_entities(value: Any, key: str = "") -> list[tuple[str, bool]]:
    """Return every entity ID in the data, and whether its field is for entities."""
    if isinstance(value, dict):
        return [found for k, v in value.items() for found in _named_entities(v, str(k))]
    if isinstance(value, list):
        return [found for v in value for found in _named_entities(v, key)]
    if not isinstance(value, str):
        return []
    is_field = "entity" in key or "entities" in key
    return [
        (part, is_field)
        for part in (part.strip().lower() for part in value.split(","))
        if is_field or valid_entity_id(part)
    ]


def _has_template(value: Any) -> bool:
    """Return True if a template is hidden anywhere in the data."""
    if isinstance(value, dict):
        return any(_has_template(k) or _has_template(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_has_template(v) for v in value)
    return isinstance(value, str) and is_template_string(value)


class CallActionTool(AccessTool):
    """Run an action that was chosen by name."""

    name = f"{PREFIX}__call_action"
    title = "Call an action"
    description = (
        f"Run one of the actions from {PREFIX}__list_actions and get its answer, if it has one. "
        "Call that tool first to see the fields. Only change something when the user asks for it."
    )
    annotations = llm.ToolAnnotations(
        read_only=False, destructive=True, idempotent=False, open_world=True
    )
    parameters = probatio.Schema(
        {
            probatio.Required("action", description="For example 'weather.get_forecasts'."): _TEXT,
            probatio.Optional(
                "data", description="The fields of the action, also entity_id. No templates."
            ): dict,
        }
    )

    @staticmethod
    @override
    def is_allowed(access: Access) -> bool:
        return bool(access.actions)

    @override
    async def async_run(
        self, hass: HomeAssistant, args: dict[str, Any], access: Access, context: llm.LLMContext
    ) -> JsonObjectType:
        action = args["action"].lower()
        # An action that was not chosen looks the same as one that does not exist.
        if action not in access.actions or not hass.services.has_service(*split_entity_id(action)):
            raise ToolError(f"Not found: {action}. {PREFIX}__list_actions shows what you can run.")
        data = args.get("data", {})
        # These could reach entities that are hidden.
        if groups := {"area_id", "device_id", "floor_id", "label_id", "target"} & set(data):
            raise ToolError(f"Use entity_id instead of {', '.join(sorted(groups))}.")
        if _has_template(data):
            raise ToolError("Templates cannot be used.")
        registry = er.async_get(hass)
        for entity_id, is_field in _named_entities(data):
            exists = (
                hass.states.get(entity_id) is not None or registry.async_get(entity_id) is not None
            )
            if (exists and not access.can_read_entity(hass, entity_id)) or (
                is_field and not exists
            ):
                raise ToolError(f"Not found: {entity_id}")
        domain, service = split_entity_id(action)
        returns = hass.services.supports_response(domain, service) is not SupportsResponse.NONE
        try:
            response = await hass.services.async_call(
                domain,
                service,
                data,
                blocking=True,
                context=context.context,
                return_response=returns,
            )
        except Unauthorized as err:
            raise ToolError(
                f"{action} refused this user. Its integration may have its own setting for who "
                "can use it."
            ) from err
        except vol.Invalid as err:
            raise ToolError(str(err)) from err
        if returns:
            return {"success": True, "response": _json_value(response)}
        return {"success": True}


TOOLS: tuple[Callable[[ConfigEntry], AccessTool], ...] = (
    GetInstructionsTool,
    GetStatesTool,
    GetListItemsTool,
    ChangeListTool,
    GetEventsTool,
    CreateEventTool,
    ControlDevicesTool,
    ControlMediaTool,
    ControlSecurityTool,
    RunAutomationTool,
    SaveAutomationTool,
    GetHelperConfigTool,
    ControlHelpersTool,
    SaveHelperTool,
    ListActionsTool,
    CallActionTool,
)
