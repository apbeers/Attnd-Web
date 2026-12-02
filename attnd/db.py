"""Database helpers every app's models share."""

from django.db import models
from django.db.models import CharField, F, Func
from django.db.models.lookups import Exact


def json_is(field, kind):
    """A CHECK constraint that a JSON column holds `kind` ('object' / 'array'): jsonb_typeof in Postgres
    (docs/archive/db-review.md §5). Code always writes dicts / lists there; this keeps a bad import or a hand edit in the
    admin from storing `null` or a string that every reader would have to guard against."""
    model_field = field
    return models.CheckConstraint(
        condition=Exact(Func(F(model_field), function='jsonb_typeof', output_field=CharField()), kind),
        name=f'%(app_label)s_%(class)s_{field}_is_{kind}')
