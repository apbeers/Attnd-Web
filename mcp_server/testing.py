"""Test helper: call a capability as an MCP client would, by its own tool when it has one (core) and otherwise through
the gateway (describe_action, then run_read / run_action), so tests don't depend on which tier a capability is in."""

from agent import capabilities as K
from mcp_server import service


def call(principal, name, args=None):
    args = args or {}
    cap = K.get(name)
    if cap is None or cap.exposure['mcp'] == 'core':
        return service.call(principal, name, args)
    if cap.kind == 'write':
        service.call(principal, 'describe_action', {'name': name})
    return service.call(principal, 'run_read' if cap.kind == 'read' else 'run_action', {'name': name, 'args': args})
