# CLAUDE.md

A Home Assistant custom integration (domain `mcp_access_control`) with a set of tools for AI agents, where an administrator chooses for each user what an AI may see and do.

## Rules

- Everything is in English, except `translations/da.json`.
- Everything is hidden for a user until an administrator opens it. That includes administrators, and new areas after an upgrade.
- `areas.py` is the complete list of actions and core tools that an area gives. It does not cover the tools of other integrations, which `toolsets.py` passes on. Any other action can only be called if an administrator chose it by name for that user, and `actions.py` lists what can never be chosen.
- Do not add code for one particular integration. An integration that needs something more has its own actions and settings. `toolsets.py` treats every set of tools alike; only the ones that reach the home itself (`NOT_TOOLSETS`) are left out.
- No tool may change the setup of Home Assistant, except that `editor.py` creates and edits automations, scripts, scenes and helpers for a user with write access to them. It uses the files and checks of the editor in Home Assistant, cannot delete, and keeps what was there so that it can be undone. Nothing else: no other configuration, registries, integrations, restarts or files. `other` and `system` can only be read.
- `helpers.py` creates and edits the simple helpers in the same way: checked by Home Assistant, not deleted, and possible to undo.
- Check access both when listing tools and when calling them. A hidden entity looks the same as one that does not exist, also in error messages.
- A user without access gets no tools, never an error. An error would refuse the whole `/api/mcp` address, also the tools of other integrations.
- Access with a time limit must never last longer than chosen. `access.py` checks the time on every request, and `limits.py` makes the end permanent. What cannot be read counts as ended.
- Websocket commands and the panel require an administrator.
- Use synthetic data in tests. Never commit personal data, addresses or tokens.

## Releases

Raise `version` in `manifest.json` and add a section with that number at the top of `CHANGELOG.md`. When that is pushed to `main` and the checks pass, the workflow makes the release with that text. HACS users get releases, not `main`.

## Development

    pip install -r requirements_test.txt
    ruff check . && ruff format --check . && pytest -q -n auto
