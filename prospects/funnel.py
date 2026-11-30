"""Funnel stats (owner, Nov 30, 2026): how prospects move through the pipeline, for the last 30 / 90 days and all
time. A window is a cohort: the prospects found in it, and how far each of them has got since.

Stages (each counts the prospects that reached it, whatever their status is now):
found → test event (one was made) → pitched (a pitch logged sent / replied / declined / bounced) → replied (a pitch
logged replied, or the status is Interested or later) → handed over (claimed, handed over or Won) → paid (its event
is paid). Conversion = each stage as a share of found and of the stage before it. `statuses` counts the cohort by
its current pipeline status.
"""

from datetime import timedelta

from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

WINDOWS = (('last_30_days', 30), ('last_90_days', 90), ('all_time', None))
STAGES = (('found', 'Found'), ('test_event', 'Test event'), ('pitched', 'Pitched'), ('replied', 'Replied'),
          ('handed_over', 'Handed over'), ('paid', 'Paid'))


def _pct(part, whole):
    return round(100 * part / whole) if whole else 0


def _window(qs):
    from prospects.models import PitchDraft, Prospect
    pitched = PitchDraft.objects.filter(prospect=OuterRef('pk'), status__in=['sent', 'replied', 'declined', 'bounced'])
    replied = PitchDraft.objects.filter(prospect=OuterRef('pk'), status='replied')
    later = [Prospect.INTERESTED, Prospect.CLAIMED, Prospect.WON]
    handed = Q(handed_over_at__isnull=False) | Q(status__in=[Prospect.CLAIMED, Prospect.WON])
    agg = qs.annotate(has_pitch=Exists(pitched), has_reply=Exists(replied)).aggregate(
        found=Count('pk'),
        test_event=Count('pk', filter=Q(event__isnull=False)),
        pitched=Count('pk', filter=Q(has_pitch=True)),
        replied=Count('pk', filter=Q(has_reply=True) | Q(status__in=later)),
        handed_over=Count('pk', filter=handed),
        paid=Count('pk', filter=Q(event__paid=True)),
    )
    stages, previous = [], None
    for key, label in STAGES:
        n = agg[key]
        stages.append({'key': key, 'label': label, 'count': n, 'of_found': _pct(n, agg['found']),
                       'of_previous': _pct(n, previous) if previous is not None else 100 if n else 0})
        previous = n
    statuses = dict(qs.values_list('status').annotate(n=Count('pk')).values_list('status', 'n'))
    return {'stages': stages,
            'statuses': [{'status': v, 'label': lbl, 'count': statuses.get(v, 0)} for v, lbl in Prospect.STATUS_CHOICES]}


def stats(user):
    from prospects.models import Prospect
    if not user.has_perm('prospects.view_prospect'):
        raise PermissionError('Prospects are for staff only.')
    now = timezone.now()
    out = {}
    for key, days in WINDOWS:
        qs = Prospect.objects.all()
        if days:
            qs = qs.filter(created_at__gte=now - timedelta(days=days))
        out[key] = _window(qs)
    return {'windows': out, 'note': 'A window counts the prospects found in it and how far each has got since.'}
