"""Constants for the ha-mcp-access-control integration."""

DOMAIN = "mcp_access_control"
API_NAME = "ha-mcp-access-control"
PREFIX = "ha"
MCP_SERVER = "mcp_server"

CONF_ACCESS = "access"
CONF_ACTIONS = "actions"
CONF_TOOLSETS = "toolsets"
CONF_INSTRUCTIONS = "instructions"
MAX_INSTRUCTIONS_LENGTH = 10_000

HIDDEN = "none"
READ = "read"
WRITE = "write"
LEVELS = (HIDDEN, READ, WRITE)
