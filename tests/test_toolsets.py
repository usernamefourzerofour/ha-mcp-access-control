"""Tests of the tools of other integrations, through the MCP server."""

import json
from typing import Any

from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
import probatio
import pytest

from custom_components.mcp_access_control.const import DOMAIN

from .conftest import Agent, MakeAgent

READS = llm.ToolAnnotations(read_only=True, destructive=False)


class FakeTool(llm.Tool):
    """Tells who called it."""

    integration = "router"
    parameters = probatio.Schema({probatio.Optional("text"): str})

    def __init__(self, name: str, annotations: llm.ToolAnnotations | None = None) -> None:
        """Initialize the tool."""
        self.name = name
        self.description = f"Description of {name}"
        if annotations:
            self.annotations = annotations

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        """Return the arguments and the user."""
        args = self.parameters(tool_input.tool_args)
        if args.get("text") == "fail":
            raise HomeAssistantError("The router said no")
        assert llm_context.context
        return llm.ToolResult(
            data={"tool": tool_input.tool_name, "user": llm_context.context.user_id, **args}
        )


class FakeAPI(llm.API):
    """A set of tools."""

    def __init__(self, hass: HomeAssistant, id_: str, tools: list[llm.Tool], **kw: Any) -> None:
        """Initialize the set."""
        super().__init__(hass=hass, id=id_, name=id_.title(), **kw)
        self.tools = tools
        self.broken = False
        self.asked = 0

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        """Return the tools."""
        self.asked += 1
        if self.broken:
            raise RuntimeError("broken")
        return llm.APIInstance(self, f"Prompt of {self.id}", llm_context, list(self.tools))


@pytest.fixture
def router(server: HomeAssistant) -> FakeAPI:
    """Return a set that requires an administrator, like an integration that relies on us."""
    tools: list[llm.Tool] = [
        FakeTool("router_status", READS),
        FakeTool("router_reboot", llm.ToolAnnotations(read_only=False)),
        FakeTool("router_unmarked"),
    ]
    api = FakeAPI(server, "router", tools, requires_admin=True)
    llm.async_register_api(server, api)
    return api


def allow(agent: Agent, **levels: str | list[str]) -> None:
    """Replace the sets of tools of the user."""
    entry = agent.hass.config_entries.async_entries(DOMAIN)[0]
    sets = {**entry.options.get("toolsets", {}), agent.user_id: levels}
    agent.hass.config_entries.async_update_entry(entry, options={**entry.options, "toolsets": sets})


async def call(agent: Agent, name: str, **arguments: Any) -> tuple[bool, str]:
    """Call a tool by its full name. Return if it failed, and the text."""
    result = await agent.rpc("tools/call", {"name": name, "arguments": arguments})
    return bool(result.get("isError")), result["content"][0]["text"]


@pytest.mark.parametrize("group_id", ["system-users", "system-admin"])
async def test_hidden_from_the_start(make_agent: MakeAgent, router: FakeAPI, group_id: str) -> None:
    """Nobody gets the tools before they are given, and the integration is not even asked."""
    agent = await make_agent(group_id, lists="read")
    assert not {name for name in await agent.tools() if name.startswith("router")}
    failed, text = await call(agent, "router_status")
    unknown = await call(agent, "no_such_tool")
    assert failed and unknown == (True, text.replace("router_status", "no_such_tool"))
    assert router.asked == 0


async def test_levels(make_agent: MakeAgent, router: FakeAPI) -> None:
    """Reading gives what says that it reads. Writing gives the rest, also to other users."""
    agent = await make_agent()
    allow(agent, router="read")
    assert await agent.tools() == {"router_status", "ha__get_instructions", "ha__llm__GetDateTime"}
    failed, text = await call(agent, "router_status", text="hi")
    assert not failed
    assert json.loads(text) == {"tool": "router_status", "user": agent.user_id, "text": "hi"}
    for name in ("router_reboot", "router_unmarked"):
        failed, text = await call(agent, name)
        assert failed and "not found" in text

    allow(agent, router="write")
    assert {"router_status", "router_reboot", "router_unmarked"} <= await agent.tools()
    assert not (await call(agent, "router_reboot"))[0]
    listed = {tool["name"]: tool for tool in (await agent.rpc("tools/list"))["tools"]}
    assert listed["router_status"]["annotations"]["readOnlyHint"] is True
    assert listed["router_reboot"]["annotations"]["readOnlyHint"] is False
    assert listed["router_status"]["inputSchema"]["properties"]["text"] == {"type": "string"}

    allow(agent)
    assert await agent.tools() == set()
    assert (await call(agent, "router_status"))[0]


async def test_tools_chosen_one_by_one(make_agent: MakeAgent, router: FakeAPI) -> None:
    """Exactly the chosen tools are given, also when the integration gets new ones."""
    agent = await make_agent()
    own = {"ha__get_instructions", "ha__llm__GetDateTime"}
    allow(agent, router=["router_reboot"])
    assert await agent.tools() == {"router_reboot"} | own
    assert not (await call(agent, "router_reboot"))[0]
    failed, text = await call(agent, "router_status")
    assert failed and "not found" in text
    router.tools.append(FakeTool("router_new", READS))
    assert await agent.tools() == {"router_reboot"} | own
    allow(agent, router=[])
    assert await agent.tools() == set()


async def test_choose_tools_on_the_page(
    server: HomeAssistant, make_agent: MakeAgent, router: FakeAPI, hass_ws_client: Any
) -> None:
    """A tick starts from the level that the user has."""
    agent, other = await make_agent(), await make_agent()
    client = await hass_ws_client(server)

    async def send(command: str, **data: Any) -> dict[str, Any]:
        data = {"user": agent.user_id, "toolset": "router", **data}
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        return await client.receive_json()

    def saved() -> Any:
        entry = server.config_entries.async_entries(DOMAIN)[0]
        return entry.options["toolsets"][agent.user_id].get("router")

    allow(other, router="read")
    assert (await send("set_toolset", level="read"))["success"]
    assert (await send("set_tool", tool="router_reboot", allowed=True))["success"]
    assert saved() == ["router_reboot", "router_status"]
    assert (await send("set_toolset", level="write"))["success"]
    assert (await send("set_tool", tool="router_reboot", allowed=False))["success"]
    assert saved() == ["router_status", "router_unmarked"]
    for wrong in ({"tool": "no"}, {"tool": "router_reboot", "toolset": "assist"}, {"user": "x"}):
        result = await send("set_tool", **{"tool": "router_reboot", "allowed": True, **wrong})
        assert not result["success"]
    assert saved() == ["router_status", "router_unmarked"]

    # Two quick changes both count.
    message = {"type": f"{DOMAIN}/set_tool", "user": agent.user_id, "toolset": "router"}
    await client.send_json_auto_id({**message, "tool": "router_reboot", "allowed": True})
    await client.send_json_auto_id({**message, "tool": "router_status", "allowed": False})
    assert (await client.receive_json())["success"] and (await client.receive_json())["success"]
    assert saved() == ["router_reboot", "router_unmarked"]

    # One can be taken away while the integration fails, but not given.
    router.broken = True
    assert not (await send("set_tool", tool="router_status", allowed=True))["success"]
    assert (await send("set_tool", tool="router_reboot", allowed=False))["success"]
    assert (await send("set_tool", tool="router_unmarked", allowed=False))["success"]
    assert saved() is None
    router.broken = False
    assert "router_status" in await other.tools()


async def test_users_are_separate(make_agent: MakeAgent, router: FakeAPI) -> None:
    """The tools of one user are not given to another."""
    allow(await make_agent(), router="write")
    assert await (await make_agent()).tools() == set()


async def test_errors_of_the_tool(make_agent: MakeAgent, router: FakeAPI) -> None:
    """The message of the integration reaches the AI."""
    agent = await make_agent()
    allow(agent, router="read")
    failed, text = await call(agent, "router_status", text="fail")
    assert failed and "The router said no" in text


async def test_access_taken_away_during_a_call(make_agent: MakeAgent, router: FakeAPI) -> None:
    """The access is checked again when the tool runs, not only when it is listed."""
    agent = await make_agent()
    allow(agent, router="read")
    context = llm.LLMContext("test", Context(user_id=agent.user_id), "en", None, None)
    instance = await llm.async_get_api(agent.hass, DOMAIN, context)
    allow(agent)
    result = await instance.async_call_tool(llm.ToolInput("router_status", {}))
    assert result.error and result.data == {"error": "The user has not given access."}


async def test_a_broken_integration_stops_nobody(
    server: HomeAssistant, make_agent: MakeAgent, router: FakeAPI
) -> None:
    """The other tools still work when one integration fails."""
    llm.async_register_api(server, FakeAPI(server, "mail", [FakeTool("mail_list", READS)]))
    agent = await make_agent(lists="read")
    allow(agent, router="write", mail="read", gone="write")
    router.broken = True
    names = await agent.tools()
    assert {"mail_list", "ha__get_list_items"} <= names
    assert "router_status" not in names


async def test_a_name_is_used_once(
    server: HomeAssistant, make_agent: MakeAgent, router: FakeAPI
) -> None:
    """Another integration cannot take over a tool, or one of ours."""
    tools: list[llm.Tool] = [FakeTool("router_status", READS), FakeTool("ha__get_states", READS)]
    llm.async_register_api(server, FakeAPI(server, "zzz", tools))
    agent = await make_agent(devices="read")
    allow(agent, router="read", zzz="read")
    names = [tool["name"] for tool in (await agent.rpc("tools/list"))["tools"]]
    assert len(names) == len(set(names))
    assert "states" in await agent.call("get_states")


async def test_not_past_the_areas(server: HomeAssistant, make_agent: MakeAgent) -> None:
    """The sets that reach the home itself cannot be opened here."""
    agent = await make_agent()
    allow(agent, homeassistant="write", assist="write", **{DOMAIN: "write"})
    assert await agent.tools() <= {"ha__get_instructions", "ha__llm__GetDateTime"}


async def test_selected_directly_refuses_everyone_else(
    server: HomeAssistant, make_agent: MakeAgent, router: FakeAPI
) -> None:
    """The mistake that is easy to make gives too little, not too much."""
    agent = await make_agent()
    allow(agent, router="read")
    entry = server.config_entries.async_entries("mcp_server")[0]
    server.config_entries.async_update_entry(
        entry, data={**entry.data, "llm_hass_api": [DOMAIN, "router"]}
    )
    response = await agent.client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={"accept": "application/json"},
    )
    assert "router_status" not in await response.text()


async def test_no_double_tools(server: HomeAssistant, make_agent: MakeAgent) -> None:
    """An integration that is moved over keeps the names of its tools all the way."""
    llm.async_register_api(server, FakeAPI(server, "mail", [FakeTool("mail_list", READS)]))
    agent, other = await make_agent(), await make_agent()
    allow(agent, mail="read")
    entry = server.config_entries.async_entries("mcp_server")[0]
    own = {"ha__get_instructions", "ha__llm__GetDateTime"}
    for selected, for_the_other in (([DOMAIN, "mail"], {"mail_list"}), ([DOMAIN], set())):
        server.config_entries.async_update_entry(
            entry, data={**entry.data, "llm_hass_api": selected}
        )
        assert "mail_list" in await agent.tools()
        assert await agent.tools() <= {"mail_list"} | own
        assert not (await call(agent, "mail_list"))[0]
        assert await other.tools() == for_the_other

    # A conversation agent does not get its tools from the MCP server.
    server.config_entries.async_update_entry(
        entry, data={**entry.data, "llm_hass_api": [DOMAIN, "mail"]}
    )
    context = llm.LLMContext("assist", Context(user_id=agent.user_id), "en", None, None)
    instance = await llm.async_get_api(server, DOMAIN, context)
    assert "mail_list" in {tool.name for tool in instance.tools}


async def test_page(
    server: HomeAssistant, make_agent: MakeAgent, router: FakeAPI, hass_ws_client: Any
) -> None:
    """The page shows the sets and sets the access."""
    agent = await make_agent()
    client = await hass_ws_client(server)

    async def send(command: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        return await client.receive_json()

    data = (await send("get"))["result"]
    assert data["toolsets"] == [
        {
            "id": "router",
            "name": "Router",
            "available": True,
            "requires_admin": True,
            "reads": [{"name": "router_status", "description": "Description of router_status"}],
            "writes": [
                {"name": name, "description": f"Description of {name}"}
                for name in ("router_reboot", "router_unmarked")
            ],
        }
    ]
    assert data["toolset_access"][agent.user_id] == {}
    assert data["server"]["direct"] == []

    user = {"user": agent.user_id}
    assert (await send("set_toolset", **user, toolset="router", level="read"))["success"]
    assert "router_status" in await agent.tools()
    assert not (await send("set_toolset", **user, toolset="gone", level="read"))["success"]
    assert not (await send("set_toolset", **user, toolset="assist", level="read"))["success"]
    assert not (await send("set_toolset", user="x", toolset="router", level="read"))["success"]
    # Setting an area keeps the tools, and the other way around.
    assert (await send("set_access", **user, area="lists", level="read"))["success"]
    assert {"router_status", "ha__get_list_items"} <= await agent.tools()

    entry = server.config_entries.async_entries("mcp_server")[0]
    server.config_entries.async_update_entry(
        entry, data={**entry.data, "llm_hass_api": [DOMAIN, "router"]}
    )
    router.broken = True
    data = (await send("get"))["result"]
    assert data["server"]["direct"] == [{"id": "router", "name": "Router", "requires_admin": True}]
    assert data["toolsets"][0]["available"] is False
    assert (await send("set_toolset", **user, toolset="router", level="none"))["success"]
    assert (await send("get"))["result"]["toolset_access"][agent.user_id] == {}


async def test_page_command_is_for_administrators(
    server: HomeAssistant, hass_ws_client: Any, hass_read_only_access_token: str
) -> None:
    """Another user cannot give themselves access."""
    client = await hass_ws_client(server, hass_read_only_access_token)
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/set_toolset", "user": "x", "toolset": "router", "level": "write"}
    )
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    await client.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_tool",
            "user": "x",
            "toolset": "router",
            "tool": "router_status",
            "allowed": True,
        }
    )
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
