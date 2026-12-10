"""What Ask Attnd asks of the MCP server above it (attnd/hooks.py): `mcp_server` plugs in from its AppConfig.ready,
so the chat never imports it.

Providers:
- `has_mcp_connection(user)`: the person has an active MCP connection (an unrevoked McpGrant); the chat's history
  shows its "Claude (MCP)" side for them (agent/mcp_history.py).
- `mcp_capabilities()`: the MCP server's own tools as capabilities (function reads, card tools, show_component,
  card_action; mcp_server/capabilities.py), for agent/capabilities.py.
"""

from attnd.hooks import Provider

has_mcp_connection = Provider('agent.hooks.has_mcp_connection')
mcp_capabilities = Provider('agent.hooks.mcp_capabilities')
