"""The "See it work" story pipeline: story files, the manifest, publish_story (docs/web/see-it-work-story.md)."""
import io
import json
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from home import story_files, story_manifest
from home.models import StorySet

ROOT = Path(__file__).resolve().parents[1]


def png(width, height):
    """A tiny valid PNG of that size (one grey row repeated)."""
    raw = b''.join(b'\x00' + b'\x80' * width for _ in range(height))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


TRACK = '''
track = "attendee"
title = "A day"
summary = "One day."
opens = "10:30"
order = 1

[[steps]]
id = "home"
time = "10:00"
caption = "Before the gates open."
platforms = ["ios", "android"]
app = { screen = "home" }
highlight = { element = "home.header", box = [3, 12, 94, 22] }

[[steps]]
id = "wrap"
time = "21:00"
caption = "That's a wrap."
platforms = ["ios"]
seconds = 3
app = { screen = "wrap", lock = true }
'''


class StoryFileTests(SimpleTestCase):
    def test_the_repo_story_files_are_valid(self):
        tracks = story_files.load_tracks()
        self.assertEqual([t.id for t in tracks], ['attendee', 'organizer'])
        attendee = tracks[0]
        self.assertEqual(attendee.opens, '10:30')
        self.assertEqual(attendee.step('home').time, '10:00')
        self.assertEqual(attendee.step('wrap').time, '21:00')
        self.assertTrue(all(s.time for s in attendee.steps))
        self.assertTrue(all('web' in s.platforms for s in tracks[1].steps))  # the console, + the phones after Publish
        self.assertEqual(tracks[1].step('phones').platforms, ('web', 'ios', 'android'))

    def test_parse_a_track(self):
        track = story_files.parse_track(TRACK, 'attendee.toml')
        self.assertEqual([s.id for s in track.steps], ['home', 'wrap'])
        home = track.step('home')
        self.assertEqual(home.platforms, ('ios', 'android'))
        self.assertEqual(home.seconds, 4.0)
        self.assertEqual(home.highlight, story_files.Highlight('home.header', (3.0, 12.0, 94.0, 22.0)))
        self.assertTrue(track.step('wrap').app['lock'])
        self.assertIsNone(track.step('wrap').highlight)

    def bad(self, text, message):
        with self.assertRaisesRegex(story_files.StoryError, message):
            story_files.parse_track(text, 't.toml')

    def test_rejects_mistakes(self):
        self.bad('track = "x"', 'title is required')
        self.bad(TRACK.replace('time = "10:00"\n', ''), 'time is required')
        self.bad(TRACK.replace('"10:00"', '"25:00"'), 'HH:MM')
        self.bad(TRACK.replace('"21:00"', '"09:00"'), 'must not go back')
        self.bad(TRACK.replace('screen = "home"', 'screen = "nope"'), 'app.screen')
        self.bad(TRACK.replace('id = "wrap"', 'id = "home"'), 'repeat')
        self.bad(TRACK.replace('[3, 12, 94, 22]', '[50, 12, 94, 22]'), 'inside the image')
        self.bad(TRACK.replace('"ios", "android"', '"ios", "tv"'), 'platforms')
        self.bad(TRACK.replace('Before the gates open.', 'x' * 91), 'at most 90')
        self.bad(TRACK.replace('seconds = 3', 'seconds = 30'), 'seconds')
        self.bad(TRACK + '\nextra = 1\n', 'unknown keys')
        self.bad('not toml [', 'not valid TOML')

    def test_console_steps_need_a_known_page(self):
        text = '''
track = "organizer"
title = "T"
summary = "S"
[[steps]]
id = "paste"
caption = "Paste."
platforms = ["web"]
console = { page = "paste" }
'''
        self.assertEqual(story_files.parse_track(text).steps[0].console, {'page': 'paste'})
        with self.assertRaisesRegex(story_files.StoryError, 'console.page'):
            story_files.parse_track(text.replace('"paste" }', '"nope" }'))
        with self.assertRaisesRegex(story_files.StoryError, 'app is only'):
            story_files.parse_track(text.replace('console =', 'app = { screen = "home" }\nconsole ='))

    def test_file_name_must_match_the_track(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'other.toml').write_text(TRACK)
            with self.assertRaisesRegex(story_files.StoryError, 'attendee.toml'):
                story_files.load_tracks(tmp)

    def test_apps_json_is_current(self):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/story/app_plan.py'), '--check'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads((ROOT / 'home/story/apps.json').read_text())
        self.assertEqual({e['screen'] for e in plan['ios']} >= {'home', 'live', 'walk', 'urgent', 'wrap'}, True)
        home = next(e for e in plan['android'] if e['step'] == 'home')
        self.assertEqual((home['screen'], home['clock'], home['opens']), ('home', '10:00', '10:30'))
        phones = next(e for e in plan['ios'] if e['step'] == 'phones')  # no story clock on the organizer track
        self.assertEqual((phones['screen'], phones['location'], phones['clock']), ('location', 'Taco Row', None))


def capture_set(tmp, *, elements=True, videos=True):
    root = Path(tmp)
    for platform, size in (('ios', (1206, 2622)), ('android', (1344, 2992))):
        (root / platform / 'attendee').mkdir(parents=True)
        (root / platform / 'attendee' / 'home.png').write_bytes(png(*size))
    (root / 'ios' / 'attendee' / 'wrap.png').write_bytes(png(1206, 2622))
    (root / 'ios' / 'attendee' / 'home.dark.png').write_bytes(png(1206, 2622))
    if elements:
        (root / 'ios' / 'attendee' / 'home.elements.json').write_text(json.dumps([
            {'id': 'other', 'x': 1, 'y': 1, 'w': 1, 'h': 1},
            {'id': 'home.header', 'x': 4.123, 'y': 18, 'w': 91.8, 'h': 15.6}]))
    if videos:
        (root / 'videos').mkdir()
        for name in story_manifest.VIDEO_NAMES:
            for ext in ('.mp4', '.webm', '.jpg'):
                (root / 'videos' / f'{name}{ext}').write_bytes(b'v')
        (root / 'videos' / 'videos.json').write_text(json.dumps({'hero': {'width': 1920, 'height': 1080, 'seconds': 28}}))
        (root / 'videos' / 'segments.json').write_text(json.dumps({'attendee': {'home': {'clip': 'attendee', 'start': 0, 'end': 4}}}))
    (root / 'sources.json').write_text(json.dumps({'web': 'abcdef1234', 'ios': 'fedcba'}))
    return root


class ManifestTests(SimpleTestCase):
    def setUp(self):
        self.track = story_files.parse_track(TRACK, 'attendee.toml')

    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = capture_set(tmp)
            manifest = story_manifest.build([self.track], root, lambda rel: f'https://cdn/{rel}', set_name='s1',
                                            generated_at='2026-12-02T18:00:00Z',
                                            sources=json.loads((root / 'sources.json').read_text()),
                                            variant=lambda url, w: f'{url}?w={w}')
        self.assertEqual(manifest['schema'], 1)
        self.assertEqual(manifest['sources'], {'web': 'abcdef1234', 'ios': 'fedcba'})
        home = manifest['tracks'][0]['steps'][0]
        self.assertEqual(home['time'], '10:00')
        ios = home['platforms']['ios']
        self.assertEqual((ios['width'], ios['height']), (1206, 2622))
        self.assertEqual(ios['image'], 'https://cdn/ios/attendee/home.png?w=430')
        self.assertEqual(ios['image_2x'], 'https://cdn/ios/attendee/home.png?w=860')
        # The dark twin where the set has one; none for Android here.
        self.assertEqual(ios['image_dark'], 'https://cdn/ios/attendee/home.dark.png?w=430')
        self.assertEqual(ios['image_dark_2x'], 'https://cdn/ios/attendee/home.dark.png?w=860')
        self.assertNotIn('image_dark', home['platforms']['android'])
        # The exported element box wins over the hand-set one…
        self.assertEqual(ios['highlight'], {'id': 'home.header', 'x': 4.12, 'y': 18.0, 'w': 91.8, 'h': 15.6})
        # …which is the fallback where the capture exported none.
        self.assertEqual(home['platforms']['android']['highlight'],
                         {'id': 'home.header', 'x': 3.0, 'y': 12.0, 'w': 94.0, 'h': 22.0})
        self.assertEqual(home['video'], {'clip': 'attendee', 'start': 0.0, 'end': 4.0})
        wrap = manifest['tracks'][0]['steps'][1]
        self.assertEqual(list(wrap['platforms']), ['ios'])
        self.assertIsNone(wrap['platforms']['ios']['highlight'])
        self.assertIsNone(wrap['video'])
        self.assertEqual(manifest['videos']['hero'], {'mp4': 'https://cdn/videos/hero.mp4',
                                                     'webm': 'https://cdn/videos/hero.webm',
                                                     'poster': 'https://cdn/videos/hero.jpg',
                                                     'width': 1920, 'height': 1080, 'seconds': 28})

    def test_missing_captures_drop_platforms_and_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = capture_set(tmp, elements=False, videos=False)
            (root / 'ios' / 'attendee' / 'wrap.png').unlink()
            (root / 'android' / 'attendee' / 'home.png').unlink()
            manifest = story_manifest.build([self.track], root, lambda rel: rel, set_name='s', generated_at='t')
            problems = story_manifest.problems([self.track], root)
        steps = manifest['tracks'][0]['steps']
        self.assertEqual([s['id'] for s in steps], ['home'])
        self.assertEqual(list(steps[0]['platforms']), ['ios'])
        self.assertEqual(manifest['videos'], {})
        self.assertIn('missing android/attendee/home.png', problems)
        self.assertIn('missing videos/hero.mp4', problems)

    def test_bad_element_boxes_are_ignored(self):
        step = self.track.step('home')
        self.assertEqual(story_manifest.highlight(step, [{'id': 'home.header', 'x': 'a'}])['x'], 3.0)
        self.assertEqual(story_manifest.highlight(step, [{'id': 'home.header', 'x': 90, 'y': 0, 'w': 20, 'h': 5}])['x'], 3.0)
        self.assertEqual(story_manifest.highlight(step, 'nonsense')['x'], 3.0)

    def test_png_size(self):
        with tempfile.NamedTemporaryFile(suffix='.png') as fh:
            fh.write(png(7, 3))
            fh.flush()
            self.assertEqual(story_manifest.png_size(fh.name), (7, 3))
        self.assertIsNone(story_manifest.png_size('/nonexistent.png'))


class PublishStoryTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.track = story_files.parse_track(TRACK, 'attendee.toml')
        patcher = mock.patch('home.story_files.load_tracks', return_value=[self.track])
        patcher.start()
        self.addCleanup(patcher.stop)
        story_manifest.forget()
        self.addCleanup(story_manifest.forget)

    def publish(self, *args):
        out = io.StringIO()
        with override_settings(MEDIA_ROOT=self.media.name, MEDIA_URL='/media/'):
            call_command('publish_story', *args, stdout=out)
        return out.getvalue()

    def test_publishes_and_makes_current(self):
        root = capture_set(self.tmp.name)
        out = self.publish(str(root))
        row = StorySet.objects.get(current=True)
        self.assertIn('Published story set', out)
        self.assertTrue(row.name.endswith('-abcdef1'))
        ios = row.manifest['tracks'][0]['steps'][0]['platforms']['ios']
        self.assertTrue(ios['original'].startswith(f'/media/story/{row.name}/ios/attendee/home'))
        self.assertTrue(ios['original_dark'].startswith(f'/media/story/{row.name}/ios/attendee/home.dark'))
        self.assertTrue(Path(self.media.name, 'story', row.name, 'videos').is_dir())
        self.assertEqual(story_manifest.current()['set'], row.name)

    def test_a_failed_upload_keeps_the_last_good_set(self):
        StorySet.objects.create(name='good', manifest={'set': 'good'}, current=True)
        root = capture_set(self.tmp.name)
        with mock.patch('django.core.files.storage.FileSystemStorage.save', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(CommandError, 'current set is unchanged'):
                self.publish(str(root))
        self.assertEqual(StorySet.objects.get(current=True).name, 'good')
        self.assertEqual(story_manifest.current(), {'set': 'good'})

    def test_missing_captures_need_allow_missing(self):
        root = capture_set(self.tmp.name, videos=False)
        with self.assertRaisesRegex(CommandError, 'missing'):
            self.publish(str(root))
        self.publish(str(root), '--allow-missing')
        self.assertEqual(StorySet.objects.filter(current=True).count(), 1)

    def test_keeps_the_last_sets(self):
        for n in range(4):
            StorySet.objects.create(name=f'old{n}', manifest={})
        root = capture_set(self.tmp.name)
        self.publish(str(root), '--keep', '2')
        self.assertEqual(StorySet.objects.count(), 2)
        self.assertTrue(StorySet.objects.get(current=True).name.endswith('abcdef1'))

    def test_dry_run_uploads_nothing(self):
        root = capture_set(self.tmp.name)
        out = self.publish(str(root), '--dry-run')
        self.assertEqual(StorySet.objects.count(), 0)
        manifest = json.loads(out[out.index('{'):])
        self.assertTrue(manifest['tracks'][0]['steps'][0]['platforms']['ios']['original'].startswith('file://'))

    def test_empty_directory_is_refused(self):
        with self.assertRaisesRegex(CommandError, 'no captures'):
            self.publish(self.tmp.name)

    def test_no_current_set(self):
        self.assertIsNone(story_manifest.current())
