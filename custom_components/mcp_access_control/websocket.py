"""Websocket commands for the page in the sidebar. All of them require an administrator."""

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util
import probatio

from .access import actions_of, levels_of, toolsets_of
from .actions import async_describe, can_be_chosen
from .areas import AREAS, READ_ONLY_AREAS
from .const import (
    AREA,
    CONF_ACCESS,
    CONF_ACTIONS,
    CONF_INSTRUCTIONS,
    CONF_LIMITS,
    CONF_TOOLSETS,
    DOMAIN,
    HIDDEN,
    LEVELS,
    MAX_INSTRUCTIONS_LENGTH,
    MAX_LIMIT_MINUTES,
    MCP_SERVER,
    READ,
    TOOLSET,
    WRITE,
)
from .limits import async_end_expired, has_ended, limits_of, limits_with
from .toolsets import (
    NOT_TOOLSETS,
    async_change_tool,
    async_describe as async_describe_toolsets,
    async_get_toolsets,
    async_served_directly,
)


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    """Register the commands."""
    for command in (
        ws_get,
        ws_set_access,
        ws_set_action,
        ws_set_instructions,
        ws_set_limit,
        ws_undo,
        ws_set_tool,
        ws_set_toolset,
    ):
        websocket_api.async_register_command(hass, command)


def _entry(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> ConfigEntry | None:
    """Return the entry, or tell the page that there is none."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry
    connection.send_error(msg["id"], "not_loaded", "The integration is not loaded.")
    return None


async def _async_users(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return the users an AI can sign in as, those who are not administrators first."""
    users = [
        {"id": user.id, "name": user.name or user.id, "admin": user.is_admin}
        for user in await hass.auth.async_get_users()
        if user.is_active and not user.system_generated
    ]
    return sorted(users, key=lambda user: (user["admin"], user["name"].casefold()))


def _server(hass: HomeAssistant) -> dict[str, Any]:
    """Return what the page needs to know about the settings of the MCP server."""
    entries = hass.config_entries.async_entries(MCP_SERVER, include_disabled=False)
    if not entries:
        return {"installed": False}
    data = entries[0].data
    everything = data.get("all_llm_apis", False)
    selected = data.get(CONF_LLM_HASS_API) or []
    selected = [selected] if isinstance(selected, str) else selected
    direct = async_served_directly(hass)
    return {
        "installed": True,
        "selected": everything or DOMAIN in selected,
        "everything": everything,
        "bypasses": [name for api_id, name in NOT_TOOLSETS.items() if api_id in selected],
        # Sets that are also served without asking this integration.
        "direct": [
            {"id": api.id, "name": api.name, "requires_admin": api.requires_admin}
            for api in async_get_toolsets(hass)
            if api.id in direct
        ],
        "require_admin": data.get("require_admin", False),
        "read_only": data.get("read_only", False),
    }


def _page_context(
    connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> llm.LLMContext:
    """Return the context to ask other integrations for their tools, as the administrator."""
    return llm.LLMContext(
        platform=DOMAIN,
        context=connection.context(msg),
        language="*",
        assistant=None,
        device_id=None,
    )


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/get"})
@websocket_api.async_response
async def ws_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return everything the page shows."""
    if (entry := _entry(hass, connection, msg)) is None:
        return
    users = await _async_users(hass)
    toolset_access = {user["id"]: toolsets_of(entry, user["id"]) for user in users}
    llm_context = _page_context(connection, msg)
    connection.send_result(
        msg["id"],
        {
            "users": users,
            "areas": [
                {"id": area, "levels": [HIDDEN, READ] if area in READ_ONLY_AREAS else LEVELS}
                for area in AREAS
            ],
            "access": {user["id"]: levels_of(entry, user["id"]) for user in users},
            "actions": [
                {key: item[key] for key in ("action", "name", "description", "only_returns_data")}
                for item in await async_describe(hass)
            ],
            "allowed_actions": {
                user["id"]: sorted(actions_of(entry, user["id"])) for user in users
            },
            "toolsets": await async_describe_toolsets(
                hass, llm_context, {api_id for sets in toolset_access.values() for api_id in sets}
            ),
            "toolset_access": toolset_access,
            "limits": {
                user["id"]: {
                    kind: {
                        key: limit
                        for key, limit in limits_of(entry, user["id"], kind).items()
                        if not has_ended(limit)
                    }
                    for kind in (AREA, TOOLSET)
                }
                for user in users
            },
            "changes": [
                {
                    **{key: change[key] for key in ("id", "time", "user", "kind", "name")},
                    "created": change["before"] is None,
                }
                for change in entry.runtime_data.changes
            ],
            "instructions": entry.options.get(CONF_INSTRUCTIONS, ""),
            "server": _server(hass),
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_access",
        probatio.Required("user"): str,
        probatio.Required("area"): probatio.In(AREAS),
        probatio.Required("level"): probatio.In(LEVELS),
    }
)
@websocket_api.async_response
async def ws_set_access(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set the level of one area for one user, without a time limit."""
    users = {user["id"] for user in await _async_users(hass)}
    if (entry := _entry(hass, connection, msg)) is None:
        return
    if msg["user"] not in users:
        connection.send_error(msg["id"], "invalid", "Unknown user.")
        return
    if msg["area"] in READ_ONLY_AREAS and msg["level"] == WRITE:
        connection.send_error(msg["id"], "invalid", "This area can only be read.")
        return
    levels = {**levels_of(entry, msg["user"]), msg["area"]: msg["level"]}
    # Users who no longer exist are left out.
    access = {id_: v for id_, v in entry.options.get(CONF_ACCESS, {}).items() if id_ in users}
    hass.config_entries.async_update_entry(
        entry,
        options={
            **entry.options,
            CONF_ACCESS: {**access, msg["user"]: levels},
            # A new choice has no time limit until it gets one.
            CONF_LIMITS: limits_with(entry, msg["user"], AREA, msg["area"], None),
        },
    )
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_action",
        probatio.Required("user"): str,
        probatio.Required("action"): str,
        probatio.Required("allowed"): bool,
    }
)
@websocket_api.async_response
async def ws_set_action(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Let one user run one action, or stop it."""
    users = {user["id"] for user in await _async_users(hass)}
    if (entry := _entry(hass, connection, msg)) is None:
        return
    if msg["user"] not in users:
        connection.send_error(msg["id"], "invalid", "Unknown user.")
        return
    action = msg["action"]
    if msg["allowed"] and not (
        can_be_chosen(action) and hass.services.has_service(*action.split(".", 1))
    ):
        connection.send_error(msg["id"], "invalid", "This action cannot be chosen.")
        return
    chosen = actions_of(entry, msg["user"]) - {action}
    if msg["allowed"]:
        chosen |= {action}
    # Users who no longer exist are left out.
    stored = {id_: v for id_, v in entry.options.get(CONF_ACTIONS, {}).items() if id_ in users}
    hass.config_entries.async_update_entry(
        entry,
        options={**entry.options, CONF_ACTIONS: {**stored, msg["user"]: sorted(chosen)}},
    )
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_toolset",
        probatio.Required("user"): str,
        probatio.Required("toolset"): str,
        probatio.Required("level"): probatio.In(LEVELS),
    }
)
@websocket_api.async_response
async def ws_set_toolset(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set the level of the tools of one other integration for one user."""
    users = {user["id"] for user in await _async_users(hass)}
    if (entry := _entry(hass, connection, msg)) is None:
        return
    if msg["user"] not in users:
        connection.send_error(msg["id"], "invalid", "Unknown user.")
        return
    toolset, level = msg["toolset"], msg["level"]
    # One that is gone can still be hidden, but not opened.
    if level != HIDDEN and toolset not in {api.id for api in async_get_toolsets(hass)}:
        connection.send_error(msg["id"], "invalid", "These tools are not available.")
        return
    _save_toolset(hass, entry, users, msg["user"], toolset, level, keep_limit=False)
    connection.send_result(msg["id"])


@callback
def _save_toolset(
    hass: HomeAssistant,
    entry: ConfigEntry,
    users: set[str],
    user: str,
    toolset: str,
    access: str | list[str],
    *,
    keep_limit: bool,
) -> None:
    """Save a level, or the names of the chosen tools."""
    async_end_expired(hass, entry)
    limit = limits_of(entry, user, TOOLSET).get(toolset) if keep_limit and access else None
    if limit is not None:
        # The chosen tools may be fewer than those that only read.
        limit = {**limit, "then": HIDDEN}
    limits = limits_with(entry, user, TOOLSET, toolset, limit)
    chosen = {k: v for k, v in toolsets_of(entry, user).items() if k != toolset}
    if access and access != HIDDEN:
        chosen[toolset] = access
    # Users who no longer exist are left out.
    stored = {id_: v for id_, v in entry.options.get(CONF_TOOLSETS, {}).items() if id_ in users}
    hass.config_entries.async_update_entry(
        entry,
        options={
            **entry.options,
            CONF_TOOLSETS: {**stored, user: chosen},
            CONF_LIMITS: limits,
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_tool",
        probatio.Required("user"): str,
        probatio.Required("toolset"): str,
        probatio.Required("tool"): str,
        probatio.Required("allowed"): bool,
    }
)
@websocket_api.async_response
async def ws_set_tool(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Allow or hide one tool of another integration for one user."""
    users = {user["id"] for user in await _async_users(hass)}
    if (entry := _entry(hass, connection, msg)) is None:
        return
    user, toolset = msg["user"], msg["toolset"]
    if user not in users:
        connection.send_error(msg["id"], "invalid", "Unknown user.")
        return
    api = next((api for api in async_get_toolsets(hass) if api.id == toolset), None)
    try:
        if api is None:
            raise ValueError
        chosen = await async_change_tool(
            api,
            _page_context(connection, msg),
            lambda: toolsets_of(entry, user).get(toolset, HIDDEN),
            msg["tool"],
            msg["allowed"],
        )
    except ValueError:
        connection.send_error(msg["id"], "invalid", "This tool is not available.")
        return
    _save_toolset(hass, entry, users, user, toolset, chosen, keep_limit=True)
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_instructions",
        probatio.Required("instructions"): probatio.All(
            str, probatio.Length(max=MAX_INSTRUCTIONS_LENGTH)
        ),
    }
)
@callback
def ws_set_instructions(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save the instructions for the AI."""
    if (entry := _entry(hass, connection, msg)) is None:
        return
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_INSTRUCTIONS: msg["instructions"].strip()}
    )
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_limit",
        probatio.Required("user"): str,
        probatio.Required("kind"): probatio.In((AREA, TOOLSET)),
        probatio.Required("key"): str,
        # None removes the limit.
        probatio.Required("minutes"): probatio.Any(
            None, probatio.All(int, probatio.Range(min=1, max=MAX_LIMIT_MINUTES))
        ),
        probatio.Optional("then", default=HIDDEN): probatio.In((HIDDEN, READ)),
    }
)
@websocket_api.async_response
async def ws_set_limit(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Let the access of one user to one thing end by itself, or not."""
    users = {user["id"] for user in await _async_users(hass)}
    if (entry := _entry(hass, connection, msg)) is None:
        return
    user, kind, key = msg["user"], msg["kind"], msg["key"]
    if user not in users:
        connection.send_error(msg["id"], "invalid", "Unknown user.")
        return
    # What has ended is not opened again by removing its limit.
    async_end_expired(hass, entry)
    access = (levels_of if kind == AREA else toolsets_of)(entry, user).get(key, HIDDEN)
    if access == HIDDEN:
        connection.send_error(msg["id"], "invalid", "There is no access to limit.")
        return
    if msg["then"] == READ and access != WRITE:
        # Tools chosen one by one may be fewer than those that only read.
        connection.send_error(msg["id"], "invalid", "This can only be hidden afterwards.")
        return
    limit = None
    if msg["minutes"] is not None:
        until = dt_util.utcnow().timestamp() + msg["minutes"] * 60
        limit = {"until": until, "then": msg["then"]}
    limits = limits_with(entry, user, kind, key, limit)
    hass.config_entries.async_update_entry(
        entry,
        options={**entry.options, CONF_LIMITS: {k: v for k, v in limits.items() if k in users}},
    )
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {probatio.Required("type"): f"{DOMAIN}/undo", probatio.Required("change"): str}
)
@websocket_api.async_response
async def ws_undo(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Undo what an AI changed in an automation, script, scene or helper."""
    if (entry := _entry(hass, connection, msg)) is None:
        return
    try:
        await entry.runtime_data.async_undo(msg["change"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"])
