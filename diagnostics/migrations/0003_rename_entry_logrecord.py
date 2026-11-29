"""Record format v2 (docs/logging.md): DiagnosticEntry becomes LogRecord (same table rows, renamed), app lines get
their platform as `source` (was "app")."""
from django.db import migrations


def app_source_to_platform(apps, schema_editor):
    LogRecord = apps.get_model('diagnostics', 'LogRecord')
    for platform in ('ios', 'android'):
        LogRecord.objects.filter(source='app', session__platform=platform).update(source=platform)
    LogRecord.objects.filter(source='app').update(source='ios')  # sessions without a platform (none in practice)


def platform_to_app_source(apps, schema_editor):
    LogRecord = apps.get_model('diagnostics', 'LogRecord')
    LogRecord.objects.filter(source__in=('ios', 'android')).update(source='app')


class Migration(migrations.Migration):
    dependencies = [('diagnostics', '0002_db_review')]

    operations = [
        migrations.RenameModel('DiagnosticEntry', 'LogRecord'),
        migrations.RunPython(app_source_to_platform, platform_to_app_source),
    ]
