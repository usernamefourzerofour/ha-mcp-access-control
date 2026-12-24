"""Home Assistant's own tools that read, passed on to the users who may use them."""

import re
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers import llm

from .access import Access, async_get_access
from .areas import AREAS, CORE_TOOLS, CORE_TOOLS_FOR_EVERYTHING, OTHER
from .const import DOMAIN, PREFIX

GET_DATE_TIME = "llm__GetDateTime"

_ALL_NAMES = (*CORE_TOOLS, *CORE_TOOLS_FOR_EVERYTHING, GET_DATE_TIME)
_CORE_TOOL_NAME = re.compile(rf"\b({'|'.join(sorted(_ALL_NAMES))})\b")

HISTORY = "history__get_history"
STATISTICS = "history__search_statistics"
ENTITY_SETTINGS = "config__get_entity_settings"


def may_use(access: Access, name: str) -> bool:
    """Return True if the user may use the core tool with this name."""
    if name == GET_DATE_TIME:
        return access.any
    if name in CORE_TOOLS_FOR_EVERYTHING:
        return access.everything
    return name in CORE_TOOLS and access.can_read(CORE_TOOLS[name])


def is_reading_core_tool(tool: llm.Tool) -> bool:
    """Return True for a tool that core provides and marks as read-only."""
    return (
        tool.annotations.read_only
        # A custom integration can replace a core one and use the same tool names.
        and type(tool).__module__.startswith("homeassistant.components.")
    )


def _can_read(hass: HomeAssistant, access: Access, statistic_id: str) -> bool:
    """Return True if the user may read the entity, or the statistic without an entity."""
    if valid_entity_id(statistic_id):
        return access.can_read_entity(hass, statistic_id)
    return access.can_read(OTHER)


class CoreTool(llm.NamespacedTool):
    """A core tool under the name of this integration."""

    def __init__(self, entry: ConfigEntry, tool: llm.Tool) -> None:
        """Wrap the core tool."""
        super().__init__(PREFIX, tool)
        self.entry = entry
        self.integration = DOMAIN
        # Descriptions refer to other tools by the name they have in core.
        if tool.description:
            self.description = _CORE_TOOL_NAME.sub(rf"{PREFIX}__\1", tool.description)

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        """Check the access as it is now, and call the core tool."""
        access = await async_get_access(hass, self.entry, llm_context)
        if not may_use(access, self.tool.name):
            return llm.ToolResult(data={"error": "The user has not given access."}, error=True)
        # The tools below reach the entities of every area.
        ids: list[str] = []
        if self.tool.name == HISTORY:
            ids = tool_input.tool_args.get("statistic_ids") or []
        elif self.tool.name == ENTITY_SETTINGS:
            ids = [tool_input.tool_args.get("entity_id") or ""]
        ids = [ids] if isinstance(ids, str) else ids
        if hidden := [str(id_) for id_ in ids if not _can_read(hass, access, str(id_).strip())]:
            return llm.ToolResult(data={"error": f"Not found: {', '.join(hidden)}"}, error=True)
        result = await super().async_call(hass, tool_input, llm_context)
        if self.tool.name == STATISTICS and not all(access.can_read(area) for area in AREAS):
            result.data["statistics"] = [
                item
                for item in result.data["statistics"]
                if _can_read(hass, access, item["statistic_id"])
            ]
            result.data.pop("total", None)
        return result
