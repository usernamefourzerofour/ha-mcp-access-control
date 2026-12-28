"""Tests of who can do what, through the HTTP endpoint of the MCP server."""

from importlib import import_module
from typing import Any

from homeassistant import components
from homeassistant.const import EVENT_CALL_SERVICE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, llm
import pytest

from custom_components.mcp_access_control.areas import (
    ACTIONS,
    AREAS,
    CORE_TOOLS,
    CORE_TOOLS_FOR_EVERYTHING,
    READ_ONLY_AREAS,
    area_of,
)

from .conftest import MakeAgent

BASE = {"ha__get_instructions", "ha__get_states", "ha__llm__GetDateTime"}
WRITERS = {
    "lists": {"ha__change_list"},
    "calendars": {"ha__create_event"},
    "devices": {"ha__control_devices"},
    "media": {"ha__control_media"},
    "security": {"ha__control_security"},
    "automations": {"ha__run_automation", "ha__save_automation"},
    "helpers": {"ha__control_helpers", "ha__save_helper"},
}


@pytest.mark.parametrize("name", sorted({*CORE_TOOLS, *CORE_TOOLS_FOR_EVERYTHING}))
def test_core_tools_exist_and_only_read(name: str) -> None:
    """Every listed core tool exists in this Home Assistant version and only reads."""
    module = import_module(f"{components.__name__}.{name.split('__')[0]}.llm")
    tools = [
        cls
        for cls in vars(module).values()
        if isinstance(cls, type) and issubclass(cls, llm.Tool) and vars(cls).get("name") == name
    ]
    assert len(tools) == 1
    assert tools[0].annotations.read_only is True


@pytest.mark.parametrize("group_id", ["system-users", "system-admin"])
async def test_nothing_from_the_start(make_agent: MakeAgent, group_id: str) -> None:
    """A new user gets an empty list and not an error, also an administrator."""
    agent = await make_agent(group_id)
    assert await agent.tools() == set()
    assert "not found" in await agent.fail("get_states")


@pytest.mark.parametrize("area", AREAS)
async def test_one_area(make_agent: MakeAgent, area: str) -> None:
    """Reading one area gives no tool of another, and writing gives the tools that write."""
    agent = await make_agent(**{area: "read"})
    names = await agent.tools()
    core = {f"ha__{name}" for name, needed in CORE_TOOLS.items() if needed == area}
    own = {
        "lists": {"ha__get_list_items"},
        "calendars": {"ha__get_events"},
        "helpers": {"ha__get_helper_config"},
    }.get(area, set())
    assert BASE | own <= names <= BASE | own | core
    listed = (await agent.rpc("tools/list"))["tools"]
    assert all(tool["annotations"]["readOnlyHint"] for tool in listed)
    agent.give(**{area: "write"})
    # Also if "write" is stored for an area that can only be read.
    extra = set() if area in READ_ONLY_AREAS else WRITERS[area]
    assert await agent.tools() == names | extra
    agent.give()
    assert await agent.tools() == set()


async def test_everything(make_agent: MakeAgent) -> None:
    """Tools that see everything need every area, and none for the rest of the setup."""
    everything = dict.fromkeys(AREAS, "write")
    agent = await make_agent(**everything)
    names = await agent.tools()
    assert {"ha__homeassistant__render_template", "ha__search__search"} <= names
    writing = {
        tool["name"]
        for tool in (await agent.rpc("tools/list"))["tools"]
        if not tool["annotations"]["readOnlyHint"]
    }
    assert writing == set().union(*WRITERS.values())
    for tool in ("homeassistant__call_action", "config__remove_entity", "config__start_flow"):
        assert "not found" in await agent.fail(tool)
    agent.give(**{**everything, "security": "none"})
    assert not {"ha__homeassistant__render_template", "ha__search__search"} & await agent.tools()


async def test_users_are_separate(make_agent: MakeAgent) -> None:
    """The access of one user gives nothing to another."""
    await make_agent(lists="write")
    other = await make_agent(calendars="read")
    assert not {"ha__change_list", "ha__get_list_items"} & await other.tools()


async def test_states(make_agent: MakeAgent) -> None:
    """Hidden entities look as if they do not exist."""
    agent = await make_agent(devices="read")
    states = (await agent.call("get_states"))["states"]
    assert {state["entity_id"] for state in states} == {"switch.plug", "cover.blind"}
    result = await agent.call("get_states", entity_id=["lock.door", "lock.gone", "switch.plug"])
    assert result["not_found"] == ["lock.door", "lock.gone"]
    assert result["total"] == 1
    assert (await agent.call("get_states", domain="lock"))["total"] == 0


async def test_history_and_settings(make_agent: MakeAgent) -> None:
    """The tools that take any entity do not show hidden ones."""
    agent = await make_agent(system="read")
    assert "Not found" in await agent.fail("history__get_history", statistic_ids=["sensor.a"])
    assert "Not found" in await agent.fail("history__get_history", statistic_ids=["x:energy"])
    assert "Not found" in await agent.fail("config__get_entity_settings", entity_id="lock.door")
    assert (await agent.call("history__search_statistics"))["statistics"] == []
    agent.give(system="read", other="read")
    await agent.call("history__get_history", statistic_ids=["sensor.outdoor"])
    assert "Not found" in await agent.fail("history__get_history", statistic_ids=["lock.door"])


async def test_areas_of_entities(server: HomeAssistant) -> None:
    """Covers that may open the house and settings of devices are not ordinary devices."""
    assert area_of(server, "cover.blind") == "devices"
    assert area_of(server, "cover.garage") == "security"
    assert area_of(server, "cover.mystery") == "security"
    assert area_of(server, "person.someone") == "other"
    registry = er.async_get(server)
    for domain, area in (("switch", "other"), ("lock", "security")):
        entry = registry.async_get_or_create(
            domain, "test", "1", entity_category=EntityCategory.CONFIG
        )
        assert area_of(server, entry.entity_id) == area


def _calls(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Collect the actions that are run."""
    calls: list[dict[str, Any]] = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, lambda event: calls.append(event.data))
    return calls


async def test_control(server: HomeAssistant, make_agent: MakeAgent) -> None:
    """Only the listed actions on entities of the area are run."""
    agent = await make_agent(devices="write", security="read")
    calls = _calls(server)
    plug = ["switch.plug"]
    for action, entity_id, data in (
        ("lock.unlock", ["lock.door"], {}),
        ("cover.open_cover", ["cover.garage"], {}),
        ("cover.open_cover", ["cover.blind", "cover.mystery"], {}),
        ("switch.turn_on", ["lock.door"], {}),
        ("switch.turn_on", ["all"], {}),
        ("switch.turn_on", ["switch.gone"], {}),
        ("switch.turn_on", [], {}),
        ("switch.turn_on", plug, {"entity_id": "switch.other"}),
        ("switch.turn_on", plug, {"area_id": "kitchen"}),
        ("homeassistant.restart", plug, {}),
        ("switch.reload", plug, {}),
    ):
        await agent.fail("control_devices", action=action, entity_id=entity_id, data=data)
    await server.async_block_till_done()
    assert calls == []

    result = await agent.call("control_devices", action="switch.turn_on", entity_id=plug)
    assert result == {"success": True, "states": {"switch.plug": "on"}}
    await agent.call("control_devices", action="cover.open_cover", entity_id=["cover.blind"])
    assert [(call["domain"], call["service"]) for call in calls] == [
        ("switch", "turn_on"),
        ("cover", "open_cover"),
    ]
    assert "ha__control_security" not in await agent.tools()
    agent.give(security="write")
    await agent.call("control_security", action="lock.unlock", entity_id=["lock.door"])
    await agent.call("control_security", action="cover.open_cover", entity_id=["cover.garage"])
    await agent.fail("control_security", action="cover.open_cover", entity_id=["cover.blind"])


async def test_group_members(server: HomeAssistant, make_agent: MakeAgent) -> None:
    """A field cannot name an entity outside the area."""
    server.states.async_set("media_player.kitchen", "idle")
    agent = await make_agent(media="write")
    error = await agent.fail(
        "control_media",
        action="media_player.join",
        entity_id=["media_player.kitchen"],
        data={"group_members": ["lock.door"]},
    )
    assert "lock.door" in error


async def test_run_script(server: HomeAssistant, make_agent: MakeAgent) -> None:
    """Scripts can be run, but not with read access."""
    agent = await make_agent(automations="read")
    assert "not found" in await agent.fail("run_automation", action="script.turn_on")
    agent.give(automations="write")
    calls = _calls(server)
    await agent.call("run_automation", action="script.turn_on", entity_id=["script.good_night"])
    assert calls[0]["service"] == "turn_on"
    for action in ("automation.turn_off", "automation.reload", "scene.create"):
        await agent.fail("run_automation", action=action, entity_id=["script.good_night"])


async def test_actions_exist(hass: HomeAssistant) -> None:
    """Every listed action and field exists in this Home Assistant version."""
    from homeassistant.helpers.service import async_get_all_descriptions
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "homeassistant", {})
    wanted = {name: fields for actions in ACTIONS.values() for name, fields in actions.items()}
    for domain in {name.split(".")[0] for name in wanted}:
        assert await async_setup_component(hass, domain, {})
    descriptions = await async_get_all_descriptions(hass)
    for name, fields in wanted.items():
        domain, service = name.split(".")
        assert hass.services.has_service(domain, service), name
        known = descriptions[domain][service].get("fields", {})
        nested = {k: v for f in known.values() for k, v in f.get("fields", {}).items()}
        known = {*known, *nested}
        # Described in another way: a media picker, or valid but left out for people.
        known |= {"media_content_id", "media_content_type", "color_name", "variables"}
        assert set(fields) <= known, (name, set(fields) - known)
