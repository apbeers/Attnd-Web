from django.apps import AppConfig


class McpServerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'mcp_server'
    verbose_name = 'MCP server'

    def ready(self):
        # The Platform admin's Connected apps page (platform_admin/hooks.py) and the chat's history (agent/hooks.py):
        # neither imports the MCP server.
        from agent import hooks as agent_hooks
        from mcp_server import grants
        from mcp_server.models import McpGrant
        from platform_admin import hooks
        from mcp_server import capabilities
        agent_hooks.mcp_capabilities.provide(capabilities.capabilities)
        hooks.mcp_grants.provide(lambda: McpGrant.objects.all())
        hooks.revoke_mcp_grant.provide(lambda grant, reason='revoked': grants.revoke(grant, reason))
        agent_hooks.has_mcp_connection.provide(
            lambda user: McpGrant.objects.filter(user=user, revoked_at__isnull=True).exists())
