"""Platform → Architecture, App options (superusers) and Brand (staff; the public copy is /brand/)."""

from django.http import HttpResponse
from django.shortcuts import render

from agent.registry import agent_action
from attnd.permissions import requires
from design.brand import brand_response
from platform_admin import architecture as arch


@agent_action('platform_architecture', "Attnd's architecture (superusers).",
              help='Every client, Django app, data store and outside service with its connections, live status, '
                   'flows and the data model. ?format=md = a Markdown snapshot.',
              kind='read')
@requires('platform_admin.view_architecture')
def architecture(request):
    if request.GET.get('format') == 'md':
        response = HttpResponse(arch.markdown(), content_type='text/markdown; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="attnd-architecture.md"'
        return response
    data = arch.load()
    live = arch.status()
    tab = request.GET.get('tab') if request.GET.get('tab') in ('diagram', 'flows', 'data') else 'diagram'
    return render(request, 'platform_admin/architecture.html', {
        'tab': tab, 'diagram': arch.diagram(data, live), 'panel': arch.panel_data(data, live), 'flows': data.get('flow', []),
        'layers': arch.LAYERS, 'tags': arch.TAGS, 'models': arch.models() if tab == 'data' else [],
        'drift': arch.drift(data), 'live': live, 'agent': arch.agent_counts(), 'apps': arch.local_apps(),
        'endpoints': arch.api_endpoints(), 'push_types': data.get('push_types', {}), 'namespaces': arch.url_namespaces()})


@agent_action('platform_maintenance', 'The weekly maintenance flow (superusers).',
              help='The weekly maintenance run as a flow chart: health, upgrades, build and test, the dev gate, the '
                   'release of the proven commits, the app stores, rollback and the report, with every gate\'s red '
                   'exit and the latest recorded run (docs/ops/weekly-maintenance.md).',
              kind='read')
@requires('platform_admin.view_architecture')
def maintenance(request):
    return render(request, 'platform_admin/maintenance.html', {'tab': 'maintenance'})


def _options():
    from events import display, layout, live_activity, theme
    screens = []
    for screen in layout.SCREENS:
        types = layout.CATALOGUE.get(screen, {})
        screens.append({'key': screen, 'label': layout.SCREEN_LABELS.get(screen, screen),
                        'sections': [{'type': t, **spec} for t, spec in types.items()],
                        'defaults': [s.get('type') for s in layout.DEFAULTS.get(screen, [])]})
    return {
        'display': {'tabs': display.TABS, 'max_tabs': display.MAX_TABS, 'presets': display.PRESETS,
                    'locations_styles': display.LOCATIONS_STYLES, 'schedule_styles': display.SCHEDULE_STYLES,
                    'secondary_panes': display.SECONDARY_PANES, 'overridable': display.OVERRIDABLE_KEYS,
                    'bools': display.BOOL_KEYS, 'preset_defaults': display.PRESET_DEFAULTS,
                    'labels': display.LABELS, 'schema': display.SCHEMA_VERSION},
        'catalogue_version': layout.CATALOGUE_VERSION, 'screens': screens, 'conditions': layout.CONDITION_LABELS,
        'live_activity': {'follows': live_activity.FOLLOWS, 'buttons': live_activity.BUTTONS,
                          'default': live_activity.DEFAULT, 'max_stale': live_activity.MAX_STALE},
        'theme_roles': ['primary', 'secondary', 'tertiary'], 'theme_default': getattr(theme, 'DEFAULT', {}),
    }


@agent_action('platform_app_options', 'Every server-driven option the apps read (superusers).',
              help='Display config, tabs, styles, the screen layout catalogue (sections, parts, versions), theme '
                   'roles, Live Activity settings, with their defaults.',
              kind='read')
@requires('platform_admin.view_architecture')
def app_options(request):
    return render(request, 'platform_admin/app_options.html', {'o': _options()})


@agent_action('platform_brand', "Attnd's brand center (staff).",
              help="Logo, mark, app icon (SVG and PNG), colours, type, voice, do's and don'ts, a zip of everything; "
                   'the public copy is /brand/.',
              kind='read')
@requires('platform_admin.view_platformsettings')
def brand(request):
    return brand_response(request, 'platform_admin/brand.html')
