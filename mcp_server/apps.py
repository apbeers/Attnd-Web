from django.apps import AppConfig


class McpServerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'mcp_server'
    verbose_name = 'MCP server'

    def ready(self):
        # The Platform admin's Connected apps page (platform_admin/hooks.py): it never imports the MCP server.
        from mcp_server import grants
        from mcp_server.models import McpGrant
        from platform_admin import hooks
        hooks.mcp_grants.provide(lambda: McpGrant.objects.all())
        hooks.revoke_mcp_grant.provide(lambda grant, reason='revoked': grants.revoke(grant, reason))
