"""Connected apps (Platform sub-tab, docs/web/mcp-design.md): the MCP connections of Claude and other assistants.

Staff see and revoke their own; platform admins (`mcp_server.manage_mcp`) see and revoke everyone's. The page also
says how to connect, which tools an assistant gets, and what MCP clients did recently: their sessions (calls grouped
per connection, agent/mcp_history.py), each with a page of its calls.
"""

from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from agent.registry import agent_action
from agent.registry import param as P
from attnd.permissions import requires
from platform_admin import hooks


def _visible(user):
    rows = hooks.mcp_grants().select_related('user', 'application')
    return rows if user.has_perm('mcp_server.manage_mcp') else rows.filter(user=user)


@agent_action('platform_connected_apps', 'Connected apps (staff): Claude and other assistants connected to Attnd '
              'through MCP, who they act for.',
              help='When they were last used, the tools they get and what they did recently (sessions of tool '
                   'calls).',
              kind='read')
@requires(hooks.MCP_PERMISSION)
def connected_apps(request):
    from agent import mcp_history
    from agent import capabilities
    manage = request.user.has_perm('mcp_server.manage_mcp')
    rows = _visible(request.user)
    return render(request, 'platform_admin/connected_apps.html', {
        'active': list(rows.filter(revoked_at__isnull=True)[:100]),
        'revoked': list(rows.filter(revoked_at__isnull=False)[:20]),
        'sessions': mcp_history.session_rows(_sessions(request.user)[:30]), 'manage': manage,
        'enabled': settings.MCP_ENABLED,
        'server': settings.MCP_RESOURCE_URL, 'dev': not settings.SITE_URL.endswith('//attnd.app'),
        'tools': capabilities.mcp_tool_names(request.user),
        'reachable': capabilities.mcp_reachable_count(request.user), 'max_days': settings.MCP_GRANT_MAX_DAYS,
        'idle_days': settings.MCP_GRANT_IDLE_DAYS})


def _sessions(user):
    """MCP sessions this person may see: their own; everyone's with `mcp_server.manage_mcp`."""
    from agent.models import McpSession
    rows = McpSession.objects.select_related('user').order_by('-last_at')
    return rows if user.has_perm('mcp_server.manage_mcp') else rows.filter(user=user)


@agent_action('platform_connected_app_session', 'One MCP session on Connected apps (staff).',
              help='What Claude or another assistant did in Attnd, call by call: the tool, its arguments in short, '
                   'the outcome and approvals, result size and time.',
              kind='read')
@requires(hooks.MCP_PERMISSION)
def connected_app_session(request, session_id):
    from agent import mcp_history
    session = _sessions(request.user).filter(pk=session_id).first()
    if session is None:
        raise Http404
    return render(request, 'platform_admin/connected_app_session.html', {
        'row': mcp_history.session_rows([session])[0], 'calls': mcp_history.call_rows(session, request.user),
        'own': session.user_id == request.user.pk, 'manage': request.user.has_perm('mcp_server.manage_mcp')})


def _revoke_summary(ctx):
    grant = hooks.mcp_grants().select_related('user').filter(pk=ctx.args.get('grant_id')).first()
    if grant is None:
        return 'Revoke a connected app'
    return f'Revoke {grant.client_name or "this assistant"}’s connection for {grant.user.email}'


@agent_action('revoke_connected_app', 'Revoke an MCP connection (Claude or another assistant): its tokens stop '
              'working at once and it has to connect again.', ask='always', summary=_revoke_summary,
              params={'grant_id': P('integer', 'The connection id (from the Connected apps page)')},
              title='Revoked a connected app',
              example={'grant_id': '$grant'})
@requires(hooks.MCP_PERMISSION)
@require_POST
def revoke_connected_app(request):
    grant = get_object_or_404(_visible(request.user), pk=request.POST.get('grant_id'), revoked_at__isnull=True)
    hooks.revoke_mcp_grant(grant, f'revoked by {request.user.email}')
    messages.success(request, f'Revoked {grant.client_name or "the assistant"}’s connection for {grant.user.email}.')
    return redirect('platform:connected_apps')
