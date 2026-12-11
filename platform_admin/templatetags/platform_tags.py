from django import template

from platform_admin import areas

register = template.Library()


@register.inclusion_tag('platform_admin/_platform_nav.html', takes_context=True)
def platform_nav(context, current):
    request = context['request']
    user = request.user
    return {'areas': areas.visible(user), 'current': current, 'actions': areas.actions(user),
            'alert': _ref_alert(request, user)}


def _ref_alert(request, user):
    """The staff alert `?ref=ATTND-…` names (a banner over every Platform page the alert links to), else None."""
    from django.urls import reverse

    from attnd import staff_alerts
    from platform_admin.models import StaffAlert
    found = staff_alerts.parse(request.GET.get('ref'))
    if not found or not user.has_perm('platform_admin.change_platformsettings'):
        return None
    row = StaffAlert.objects.filter(ref=found['ref']).order_by('-created_at').first()
    return {'ref': found['ref'], 'label': staff_alerts.KINDS[found['kind']].label,
            'subject': row.subject if row else '', 'at': row.created_at if row else None,
            'url': f"{reverse('platform:staff_alerts')}?ref={found['ref']}"}


@register.simple_tag(takes_context=True)
def platform_entry(context):
    """The top bar's one Platform link ('' when the person has no platform permission)."""
    request = context.get('request')
    return areas.first_url(request.user) if request is not None else ''
