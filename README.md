# ha-mcp-access-control

A Home Assistant custom integration that lets you choose what an AI may see and do in your home, for each user it can sign in as. The AI connects through Home Assistant's own MCP server.

Home Assistant's MCP server gives every user the same tools. With this integration, one AI can get the shopping list and nothing else, while another may also turn on the lights and read your mail. Everything is hidden until you open it.

<img src="docs/page.png" alt="The page MCP access control, with one user, the areas of the home and the tools of another integration" width="800">

## Access

Open **MCP access control** in the sidebar and choose a user. Each area is hidden, read only, or read and write:

| Area | Read only | Read and write |
| --- | --- | --- |
| Lists | See items | Add, complete, change and remove items |
| Calendars | See events | Create events |
| Lights, plugs and climate (also fans, blinds, vacuum cleaners and mowers) | See their state | Turn on and off, and adjust |
| Media players | See what is playing | Play, pause, volume, source |
| Locks, alarm and gates (also valves and sirens) | See their state | Lock, unlock, open, arm and disarm |
| Automations, scripts and scenes | See what they contain and when they ran | Run, create and edit them |
| Helpers (toggles, numbers, texts, dropdowns, dates, buttons, counters, timers and schedules) | See their value and how they are set up | Change their value, create and edit them |
| Sensors and everything else | See their state | - |
| Logs, problems and history (also integrations, devices and energy) | See them | - |

- Everything is hidden from the start, for every user, also administrators.
- A change applies at once. Most AI apps only fetch the list of tools when they connect, so connect again after giving access to something new.
- Apart from automations, scripts, scenes and helpers, there is no tool that changes the setup of Home Assistant, restarts it, or adds and removes devices.
- An entity does not have to be exposed to voice assistants.

### How long

Access has no time limit unless you set one. Press **No time limit** below an area or the tools of another integration, and choose from 15 minutes to 30 days, and what is left afterwards: hidden, or read only after *Read and write*.

- It ends on time by itself, also if Home Assistant was off in the meantime.
- Choosing another level starts again without a time limit.
- Allowed actions have no time limit.

### Tools of other integrations

Other integrations can offer tools of their own. They are listed on the same page, and each is hidden, read only, or read and write for each user. You can also choose the tools one by one:

- *Read only* gives the tools that say that they only read. A tool that does not say so counts as one that can change something.
- **Show tools** lists the tools by name, with what they do. Tick them to choose exactly which ones the user gets. A tool that an update of the integration adds later is then hidden until you tick it. Choosing a level again replaces your ticks.
- The tools keep their own names, and run as the user. Settings of the integration still apply, for example which files are shared or whether it may send email.
- Do not also select the integration in the options of the MCP server. That gives its tools without asking this integration, and then the choice here has no effect. The page tells you at the top if you do. To move an integration over without a break, first set the access here for every user, and then remove it in the MCP server.
- An integration that leaves the choice of users to this one should register its tools with `requires_admin=True`. If it is selected in the MCP server by mistake, every user who is not an administrator is refused, and nobody gets more than they should.
- This only covers the tools. It does not hide the entities or actions of the integration.

### Allowed actions

The areas cover the most common things. To let an AI use something else, find the action under **Allowed actions** on the same page and allow it for the user, for example `weather.get_forecasts` or an action of a custom integration. The AI sees the allowed actions with `ha__list_actions` and runs them with `ha__call_action`.

- No action is allowed from the start.
- An action runs as the user. Its integration can still refuse, for example if it only lets administrators in, or has its own list of users.
- An entity given to an action must be one the user can already see. Whole rooms, devices and labels, and templates, are refused.
- You are responsible for what you allow: an action can do whatever its integration built it to do, and its answer can mention things that are hidden. The page marks the ones that can change something.
- Actions that belong to an area above are set there. Actions that restart, reload, update or set up Home Assistant, or that talk to its voice assistant, cannot be allowed.

Details worth knowing:

- A cover counts as a blind only if its type is awning, blind, curtain, shade or shutter. A garage door, gate, door, window or cover without a type is under *Locks, alarm and gates*. Set the type on the entity itself.
- A switch that is a setting of a device, such as "LED indicator", is under *Sensors and everything else* and can only be read. All other switches count as plugs, also one that opens a gate or feeds a freezer.
- An automation or script can do anything, also in areas that are hidden. An AI with *Read and write* to automations can write one that gets around the other choices, so only give that to an AI you trust with the whole home, preferably with a time limit.
- The AI can edit what the editor in Home Assistant can edit: what is in `automations.yaml`, `scripts.yaml` and `scenes.yaml`. The config is checked before it is saved. It cannot delete. What it changed is listed on the page under **Changes by an AI**, where you can undo it.
- Automations can react to the value of a helper, so changing one can do more than it seems.
- Other types of helpers, such as a template or a group, are not under *Helpers*. They belong to the area of what they are, and cannot be created or edited.
- Logs, and the contents of automations and scenes, can mention entities that are hidden.
- Templates and the search across everything are only available to a user who can read every area.

## Installation

Requires Home Assistant 2026.12 or later.

1. Add this repository to HACS as a custom repository of type *Integration* and download it, or copy `custom_components/mcp_access_control` from the [newest release](https://github.com/usernamefourzerofour/ha-mcp-access-control/releases/latest) to `/config/custom_components`.

   [![Open this repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=usernamefourzerofour&repository=ha-mcp-access-control&category=integration)
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **ha-mcp-access-control**.
4. Open **MCP access control** in the sidebar and give access to the user your AI signs in as.
5. Go to **Settings > Devices & services > Model Context Protocol** and its options. Select **ha-mcp-access-control**. Leave the rest unselected, also **Device control** and **Home Assistant**: they give their tools without asking this integration. Turn off **Require an administrator account** if the AI has its own user.
6. Connect the AI to `/api/mcp` on your Home Assistant, signed in as that user.

The page tells you if a setting of the MCP server is in the way.

## What it does not cover

The limit is on the tools, not on the sign-in. An AI, or anyone else, with the token of a user can also use Home Assistant's own API, which lets every user control devices and lets administrators do everything. Ordinary AI apps only use the tools. Give an AI its own user who is not an administrator.

The MCP server also has addresses that go around this integration, whatever you choose here:

- `/api/mcp/assist` is open to every user. It gives Home Assistant's own tools for the entities that are exposed to Assist. Only expose what any AI with a user may see and control, under **Settings > Voice assistants > Expose**, and turn off exposing new entities there.
- `/api/mcp/<name of a set of tools>` gives all the tools of that set, for example those of another integration. It is only open to administrators, which is one more reason not to make the AI's user one.

Actions, pages and entities of other integrations have their own settings. See also [Tools of other integrations](#tools-of-other-integrations).

## Tools

All of its own names start with `ha__`: `get_instructions`, `get_states`, `get_list_items`, `change_list`, `get_events`, `create_event`, `control_devices`, `control_media`, `control_security`, `run_automation`, `save_automation`, `get_helper_config`, `control_helpers`, `save_helper`, `list_actions` and `call_action`, and Home Assistant's own reading tools for automations, logs, history and configuration. What each area gives is listed in [`areas.py`](custom_components/mcp_access_control/areas.py). Nothing is added to it automatically when Home Assistant gets new actions.

## Help and changes

- What is new in each version: [CHANGELOG.md](CHANGELOG.md)
- Something does not work: [open an issue](https://github.com/usernamefourzerofour/ha-mcp-access-control/issues)
- A way around the access: [report it in private](SECURITY.md)

This is an unofficial project, and is not part of Home Assistant. It is written with the help of AI. [MIT license](LICENSE).
