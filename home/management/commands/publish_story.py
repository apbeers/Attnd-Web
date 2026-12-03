"""Publish a "See it work" capture set (docs/web/see-it-work-story.md → Publishing).

    python manage.py publish_story <artifact dir> [--dry-run] [--keep 5] [--source ios=<sha> …]

Checks the directory against the story files (home/story/*.toml), uploads the captures and the clips under
``story/<set>/`` in the media storage (images: the default storage; videos: Cloudinary's video storage when
Cloudinary is configured), builds the manifest with their URLs and saves it as a ``home.StorySet``. The new set
becomes current only when every upload worked, so a failed run leaves the last good set on the page. Run by the web
``story.yml`` workflow against attnd-dev only (for now).
"""
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from home import story_files, story_manifest

CONTENT_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.mp4': 'video/mp4', '.webm': 'video/webm'}


def image_storage():
    from django.core.files.storage import default_storage
    return default_storage


def video_storage():
    """Cloudinary's video storage when Cloudinary is configured (its image storage refuses videos), else the default."""
    from django.conf import settings
    from django.core.files.storage import default_storage
    if os.getenv('CLOUDINARY_URL') and 'Cloudinary' in settings.STORAGES['default']['BACKEND']:
        from cloudinary_storage.storage import VideoMediaCloudinaryStorage
        return VideoMediaCloudinaryStorage()
    return default_storage


def set_name(now, sources):
    sha = (sources.get('web') or sources.get('ios') or sources.get('android') or '')[:7]
    return now.strftime('%Y%m%d-%H%M%S') + (f'-{sha}' if sha else '')


class Command(BaseCommand):
    help = 'Upload a See it work capture set and make its story.json manifest current (docs/web/see-it-work-story.md).'

    def add_arguments(self, parser):
        parser.add_argument('directory', help='The capture set (the story-set artifact of story.yml)')
        parser.add_argument('--dry-run', action='store_true', help='Print the manifest with local paths; upload nothing')
        parser.add_argument('--keep', type=int, default=5, help='Published sets to keep (the current one included)')
        parser.add_argument('--source', action='append', default=[], metavar='REPO=SHA',
                            help='A source commit (web, ios, android); overrides sources.json')
        parser.add_argument('--allow-missing', action='store_true',
                            help='Publish even when captures or clips are missing (the page shows what exists)')

    def handle(self, *args, directory, dry_run, keep, source, allow_missing, **options):
        root = Path(directory)
        if not root.is_dir():
            raise CommandError(f'{root} is not a directory')
        try:
            tracks = story_files.load_tracks()
        except story_files.StoryError as exc:
            raise CommandError(f'story files: {exc}') from exc
        sources = story_manifest.read_json(root / 'sources.json', {})
        sources = sources if isinstance(sources, dict) else {}
        for pair in source:
            repo, _, sha = pair.partition('=')
            if repo not in ('web', 'ios', 'android') or not sha:
                raise CommandError(f'--source {pair!r}: use web=<sha>, ios=<sha> or android=<sha>')
            sources[repo] = sha
        missing = story_manifest.problems(tracks, root)
        captured = [c for c in story_manifest.captures(tracks, root) if c[4]]
        for line in missing:
            self.stdout.write(f'  {line}')
        if not captured:
            raise CommandError('no captures in the set: nothing to publish')
        if missing and not allow_missing and not dry_run:
            raise CommandError(f'{len(missing)} capture(s) or clip(s) missing (--allow-missing publishes anyway)')
        now = datetime.now(UTC)
        name = set_name(now, sources)
        generated = now.strftime('%Y-%m-%dT%H:%M:%SZ')

        if dry_run:
            manifest = story_manifest.build(tracks, root, lambda rel: f'file://{(root / rel).resolve()}',
                                            set_name=name, generated_at=generated, sources=sources)
            self.stdout.write(json.dumps(manifest, indent=2))
            return

        from attnd.images import variant
        urls = {}
        uploads = [(rel, image_storage()) for _, _, _, rel, _ in captured]
        uploads += [(rel, image_storage()) for rel in story_manifest.dark_files(tracks, root)]
        uploads += [(rel, video_storage() if rel.endswith(('.mp4', '.webm')) else image_storage())
                    for rel in story_manifest.video_files(root)]
        for rel, storage in uploads:
            data = (root / rel).read_bytes()
            target = f'story/{name}/{rel}'
            try:
                saved = storage.save(target, ContentFile(data, name=Path(rel).name))
                urls[rel] = storage.url(saved)
            except Exception as exc:
                raise CommandError(f'upload of {rel} failed ({type(exc).__name__}: {exc}); the current set is unchanged') from exc
            self.stdout.write(f'  {rel} → {urls[rel]} ({len(data) // 1024} KB)')
        manifest = story_manifest.build(tracks, root, urls.get, set_name=name, generated_at=generated,
                                        sources=sources, variant=variant)
        self._save(name, manifest, keep)
        steps = sum(len(t['steps']) for t in manifest['tracks'])
        self.stdout.write(self.style.SUCCESS(
            f'Published story set {name}: {steps} steps, {len(manifest["videos"])} videos (current).'))

    @staticmethod
    def _save(name, manifest, keep):
        from home.models import StorySet
        with transaction.atomic():
            StorySet.objects.filter(current=True).update(current=False)
            StorySet.objects.create(name=name, manifest=manifest, current=True)
            old = StorySet.objects.order_by('-created_at', '-id').values_list('id', flat=True)[max(keep, 1):]
            StorySet.objects.filter(id__in=list(old), current=False).delete()
        story_manifest.forget()
