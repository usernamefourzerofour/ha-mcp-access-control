# Security policy

This integration decides what an AI may see and do in a home, so please report a way around it in private.

**Report it** under [Security > Report a vulnerability](https://github.com/usernamefourzerofour/ha-mcp-access-control/security/advisories/new), not in a public issue. Describe what a user got that was hidden from them, and how. Leave out tokens, addresses and data from your own home.

Only the newest release gets fixes.

These are known limits and not vulnerabilities. The [README](README.md#what-it-does-not-cover) explains them:

- The token of a user also works with Home Assistant's own API.
- The addresses `/api/mcp/assist` and `/api/mcp/<name of a set of tools>` do not ask this integration.
- Tools that you select directly in the options of the MCP server are given without asking this integration.
- An action, automation or script that you allow can do anything it was built to do.
