"""What the Platform admin asks of the MCP server above it (attnd/hooks.py): `mcp_server` plugs in from its
AppConfig.ready, so the Connected apps page (platform_admin/views_mcp.py) never imports it.

Providers:
- `mcp_grants()`: every MCP grant (mcp_server.models.McpGrant.objects.all()); the page narrows it per person.
- `revoke_mcp_grant(grant, reason)`: end a connection at once (mcp_server.grants.revoke).
"""

from attnd.hooks import Provider

# Who may use MCP and see their own connections (mcp_server.grants.PERMISSION: the Staff role).
MCP_PERMISSION = 'mcp_server.use_mcp'

mcp_grants = Provider('platform_admin.hooks.mcp_grants')
revoke_mcp_grant = Provider('platform_admin.hooks.revoke_mcp_grant')
