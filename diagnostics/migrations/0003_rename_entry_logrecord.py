"""Record format v2 (docs/shared/logging.md): DiagnosticEntry becomes LogRecord (same table rows, renamed), app lines get
their platform as `source` (was "app")."""
from django.db import migrations


def app_source_to_platform(apps, schema_editor):
    LogRecord = apps.get_model('diagnostics', 'LogRecord')
    for platform in ('ios', 'android'):
        LogRecord.objects.filter(source='app', session__platform=platform).update(source=platform)
    LogRecord.objects.filter(source='app').update(source='ios')  # sessions without a platform (none in practice)


def rename_permissions(apps, schema_editor):
    """Rename the model's permissions here, so Django 6.1's post-migrate rename finds nothing to do. On a database
    where the new ones already exist (attnd.permissions' role sync creates them), the old ones are folded into them
    (their group / user grants moved) and deleted; otherwise renamed. Django's own rename refused that case and
    failed the dev release (Nov 29, 2026)."""
    Permission = apps.get_model('auth', 'Permission')
    Group = apps.get_model('auth', 'Group')
    User = apps.get_model('auth', 'User')
    for action in ('add', 'change', 'delete', 'view'):
        old = Permission.objects.filter(content_type__app_label='diagnostics', codename=f'{action}_diagnosticentry').first()
        if old is None:
            continue
        new = Permission.objects.filter(content_type__app_label='diagnostics', codename=f'{action}_logrecord').first()
        if new is None:
            old.codename, old.name = f'{action}_logrecord', f'Can {action} log record'
            old.save(update_fields=['codename', 'name'])
            continue
        for group in Group.objects.filter(permissions=old):
            group.permissions.add(new)
        for user in User.objects.filter(user_permissions=old):
            user.user_permissions.add(new)
        old.delete()


def platform_to_app_source(apps, schema_editor):
    LogRecord = apps.get_model('diagnostics', 'LogRecord')
    LogRecord.objects.filter(source__in=('ios', 'android')).update(source='app')


class Migration(migrations.Migration):
    dependencies = [('diagnostics', '0002_db_review'), ('auth', '0012_alter_user_first_name_max_length')]

    operations = [
        migrations.RenameModel('DiagnosticEntry', 'LogRecord'),
        migrations.RunPython(app_source_to_platform, platform_to_app_source),
        migrations.RunPython(rename_permissions, migrations.RunPython.noop),
    ]
