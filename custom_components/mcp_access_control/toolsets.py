"""The sets of tools that other integrations offer, passed on to the users who may use them.

Nothing here is about one particular integration: a set is whatever an integration has
registered as an LLM API. An integration that relies on this should register its API with
`requires_admin=True`. Then a mistake in the settings of the MCP server refuses too many
users instead of letting too many in.
"""

from collections.abc import Callable, Iterable
import logging
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.util.json import JsonObjectType

from .access import Access, async_get_access
from .const import DOMAIN, HIDDEN, MCP_SERVER, PREFIX, READ, WRITE

_LOGGER = logging.getLogger(__name__)

# These reach the home itself, which is what the areas are for.
NOT_TOOLSETS = {
    "assist": "Device control",
    "homeassistant": "Home Assistant",
    "ha_readonly": "ha-mcp-readonly",
    "ha_lists": "ha-mcp-lists",
}


@callback
def async_get_toolsets(hass: HomeAssistant) -> list[llm.API]:
    """Return the sets of tools that access can be given to, sorted by name."""
    return sorted(
        (
            api
            for api in llm.async_get_apis(hass)
            if api.id != DOMAIN and api.id not in NOT_TOOLSETS
        ),
        key=lambda api: api.name.casefold(),
    )


@callback
def async_served_directly(hass: HomeAssistant) -> set[str]:
    """Return the ids of the sets that the MCP server also gives without asking us."""
    entries = hass.config_entries.async_entries(MCP_SERVER, include_disabled=False)
    if not entries:
        return set()
    data = entries[0].data
    ids = {api.id for api in async_get_toolsets(hass)}
    if data.get("all_llm_apis", False):
        return ids
    selected = data.get(CONF_LLM_HASS_API) or []
    return ids & set([selected] if isinstance(selected, str) else selected)


async def async_get_instance(api: llm.API, llm_context: llm.LLMContext) -> llm.APIInstance | None:
    """Return the tools of a set, or None if its integration fails.

    An error would refuse the whole address, also the tools of the other integrations.
    Not llm.async_get_api: that requires an administrator for some sets. The callers
    check the access of the user instead.
    """
    try:
        return await api.async_get_api_instance(llm_context)
    except Exception:
        _LOGGER.exception("Could not get the tools of %s", api.name)
        return None


def may_use(access: Access, api_id: str, tool: llm.Tool) -> bool:
    """Return True if the user may use the tool. One that says nothing counts as writing."""
    level = access.toolsets.get(api_id, HIDDEN)
    if isinstance(level, list):
        return tool.name in level
    return level == WRITE or (level == READ and tool.annotations.read_only)


class ToolsetTool(llm.Tool):
    """A tool of another integration, under its own name."""

    def __init__(self, entry: ConfigEntry, api_id: str, tool: llm.Tool) -> None:
        """Wrap the tool."""
        self.entry = entry
        self.api_id = api_id
        self.tool = tool
        self.name = tool.name
        self.title = tool.title
        self.description = tool.description
        self.parameters = tool.parameters
        self.annotations = tool.annotations
        self.integration = tool.integration

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        """Check the access as it is now, and call the tool as the user."""
        access = await async_get_access(hass, self.entry, llm_context)
        if not may_use(access, self.api_id, self.tool):
            return llm.ToolResult(data={"error": "The user has not given access."}, error=True)
        result: llm.ToolResult | JsonObjectType = await self.tool.async_call(
            hass, tool_input, llm_context
        )
        return result if isinstance(result, llm.ToolResult) else llm.ToolResult(data=result)


async def async_get_tools(
    hass: HomeAssistant,
    entry: ConfigEntry,
    access: Access,
    llm_context: llm.LLMContext,
) -> tuple[list[llm.Tool], list[str], list[Any]]:
    """Return the tools that the user may use, and the prompts and serializers for them."""
    tools: dict[str, llm.Tool] = {}
    prompts: list[str] = []
    serializers: list[Any] = []
    # Home Assistant renames a tool that it gets from two places, and then an AI that knows
    # the usual name cannot find it.
    direct = async_served_directly(hass) if llm_context.platform == MCP_SERVER else set()
    for api in async_get_toolsets(hass):
        if api.id in direct or access.toolsets.get(api.id, HIDDEN) == HIDDEN:
            continue
        if (instance := await async_get_instance(api, llm_context)) is None:
            continue
        found = False
        for tool in instance.tools:
            if not may_use(access, api.id, tool):
                continue
            # Two tools with one name would make it unclear which of them is called.
            if tool.name in tools or tool.name.startswith(f"{PREFIX}__"):
                _LOGGER.warning("Left out %s of %s: the name is taken", tool.name, api.name)
                continue
            tools[tool.name] = ToolsetTool(entry, api.id, tool)
            found = True
        if found:
            prompts.append(f"{api.name}:\n{instance.api_prompt}")
            if instance.custom_serializer is not None:
                serializers.append(instance.custom_serializer)
    return list(tools.values()), prompts, serializers


def _for_page(tools: Iterable[llm.Tool]) -> list[dict[str, str]]:
    """Return the names of the tools and what they do, sorted by name."""
    return [
        {"name": tool.name, "description": tool.description or ""}
        for tool in sorted(tools, key=lambda tool: tool.name)
    ]


async def async_change_tool(
    api: llm.API,
    llm_context: llm.LLMContext,
    current: Callable[[], str | list[str]],
    name: str,
    allowed: bool,
) -> list[str]:
    """Return the names of the chosen tools after one is added or removed.

    Raises ValueError if the integration does not have the tool. The access is read
    last, so that two quick changes do not undo each other.
    """
    instance = await async_get_instance(api, llm_context)
    tools = {tool.name: tool.annotations.read_only for tool in instance.tools} if instance else {}
    before = current()
    if isinstance(before, list):
        chosen = set(before)
    elif instance is None:
        raise ValueError
    else:
        chosen = {
            tool for tool, reads in tools.items() if before == WRITE or (before == READ and reads)
        }
    if allowed:
        if name not in tools:
            raise ValueError
        return sorted(chosen | {name})
    return sorted(chosen - {name})


async def async_describe(
    hass: HomeAssistant, llm_context: llm.LLMContext, known: set[str]
) -> list[dict[str, Any]]:
    """Return what the page shows about each set, also those that are gone for now."""
    result: list[dict[str, Any]] = []
    for api in async_get_toolsets(hass):
        instance = await async_get_instance(api, llm_context)
        tools = instance.tools if instance else []
        result.append(
            {
                "id": api.id,
                "name": api.name,
                "available": instance is not None,
                "requires_admin": api.requires_admin,
                "reads": _for_page(tool for tool in tools if tool.annotations.read_only),
                "writes": _for_page(tool for tool in tools if not tool.annotations.read_only),
            }
        )
    for api_id in sorted(known - {item["id"] for item in result}):
        result.append(
            {
                "id": api_id,
                "name": api_id,
                "available": False,
                "requires_admin": False,
                "reads": [],
                "writes": [],
            }
        )
    return result
