"""Constants for the ha-mcp-access-control integration."""

DOMAIN = "mcp_access_control"
API_NAME = "ha-mcp-access-control"
PREFIX = "ha"
MCP_SERVER = "mcp_server"

CONF_ACCESS = "access"
CONF_ACTIONS = "actions"
CONF_TOOLSETS = "toolsets"
CONF_LIMITS = "limits"
CONF_INSTRUCTIONS = "instructions"
MAX_INSTRUCTIONS_LENGTH = 10_000

HIDDEN = "none"
READ = "read"
WRITE = "write"
LEVELS = (HIDDEN, READ, WRITE)

# What a time limit is on.
AREA = "area"
TOOLSET = "toolset"
MAX_LIMIT_MINUTES = 366 * 24 * 60
