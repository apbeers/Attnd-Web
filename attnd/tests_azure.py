"""The site on Azure App Service (docs/ops/azure.md): files, resized images, email, visitor addresses, the boot script."""
import base64
import importlib.util
import io
import json
import os
import tempfile
from pathlib import Path
from unittest import mock

import httpx
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.mail import EmailMultiAlternatives
from django.core.management import call_command
from django.db import connection
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from PIL import Image

from attnd import azure, images, media
from attnd.ratelimit import client_ip

AZURE = {'AZURE_STORAGE_ACCOUNT': 'attndtest', 'SITE_URL': 'https://attnd.example'}


def photo(size=(1000, 500), mode='RGB', kind='JPEG'):
    out = io.BytesIO()
    Image.new(mode, size, 'red').save(out, kind)
    return out.getvalue()


class FakeBlobs:
    """Blob Storage's answers, in memory."""

    def __init__(self):
        self.kept = {}

    def __call__(self, method, name, *, content=None, headers=None, stream=False):
        headers = headers or {}
        request = httpx.Request(method, f'https://attndtest.blob.core.windows.net/media/{name}')
        if method == 'PUT':
            self.kept[name] = (content, headers['x-ms-blob-content-type'])
            return httpx.Response(201, request=request)
        if name not in self.kept:
            return httpx.Response(404, request=request)
        if method == 'DELETE':
            del self.kept[name]
            return httpx.Response(202, request=request)
        data, kind = self.kept[name]
        status, extra = 200, {}
        if headers.get('x-ms-range'):
            first, last = (int(n) for n in headers['x-ms-range'].removeprefix('bytes=').split('-'))
            status, extra = 206, {'Content-Range': f'bytes {first}-{last}/{len(data)}'}
            data = data[first:last + 1]
        answer = httpx.Response(status, request=request, stream=httpx.ByteStream(data),
                                headers={'Content-Type': kind, 'Content-Length': str(len(data)), **extra})
        if not stream:
            answer.read()
        return answer


@override_settings(**AZURE)
class FilesTests(SimpleTestCase):
    def setUp(self):
        self.blobs = FakeBlobs()
        patch = mock.patch.object(azure, 'blob', self.blobs)
        patch.start()
        self.addCleanup(patch.stop)
        self.storage = azure.BlobStorage()
        self.get = RequestFactory().get

    def open_variant(self, url):
        sign, size, name = url.removeprefix('https://attnd.example/media/v/').split('/', 2)
        return media.variant(self.get('/'), sign, size, name)

    def test_storage_keeps_reads_and_never_overwrites(self):
        name = self.storage.save('places/a b.jpg', ContentFile(b'one'))
        self.assertEqual(self.storage.open(name).read(), b'one')
        self.assertEqual(self.storage.size(name), 3)
        self.assertNotEqual(self.storage.save(name, ContentFile(b'two')), name)
        self.assertTrue(self.storage.url(name).startswith('https://attnd.example/media/places/'))
        self.storage.delete(name)
        self.assertFalse(self.storage.exists(name))
        with self.assertRaises(FileNotFoundError):
            self.storage.open(name)

    def test_a_variant_is_made_once_and_has_the_size(self):
        self.storage.save('places/a.jpg', ContentFile(photo()))
        url = images.variant('https://attnd.example/media/places/a.jpg', 200)
        self.assertNotIn('variants/200x0/places/a.jpg', self.blobs.kept)
        first = self.open_variant(url)
        self.assertEqual(Image.open(io.BytesIO(first.content)).size, (200, 100))
        self.assertIn('variants/200x0/places/a.jpg', self.blobs.kept)
        del self.blobs.kept['places/a.jpg']
        self.assertEqual(self.open_variant(url).content, first.content)
        self.assertEqual(images.variant(url, 100), url)

    def test_crop_and_transparency(self):
        self.storage.save('a.png', ContentFile(photo((300, 300), 'RGBA', 'PNG')))
        answer = self.open_variant(images.variant('https://attnd.example/media/a.png', 80, 40, crop=True))
        self.assertEqual(Image.open(io.BytesIO(answer.content)).size, (80, 40))

    def test_only_signed_sizes(self):
        self.storage.save('a.jpg', ContentFile(photo()))
        with self.assertRaises(Http404):
            media.variant(self.get('/'), 'x' * 20, '200x0', 'a.jpg')
        with self.assertRaises(Http404):
            media.variant(self.get('/'), media.signature('200x0', 'a.jpg'), '300x0', 'a.jpg')

    def test_a_broken_image_is_answered_as_it_is(self):
        self.storage.save('a.jpg', ContentFile(b'no picture'))
        answer = self.open_variant(images.variant('https://attnd.example/media/a.jpg', 200))
        self.assertEqual(b''.join(answer.streaming_content), b'no picture')

    def test_files_cannot_run_on_our_domain(self):
        self.storage.save('a.svg', ContentFile(b'<svg/>'))
        self.storage.save('a.html', ContentFile(b'<script>'))
        svg, page = (media.media(self.get('/'), n) for n in ('a.svg', 'a.html'))
        self.assertIn('sandbox', svg['Content-Security-Policy'])
        self.assertNotIn('Content-Disposition', svg)
        self.assertEqual(page['Content-Disposition'], 'attachment')
        with self.assertRaises(Http404):
            media.media(self.get('/'), 'missing')

    def test_ranges_for_videos(self):
        self.storage.save('a.mp4', ContentFile(b'0123456789'))
        answer = media.media(self.get('/', headers={'Range': 'bytes=2-4'}), 'a.mp4')
        self.assertEqual((answer.status_code, b''.join(answer.streaming_content)), (206, b'234'))
        self.assertEqual(answer['Content-Range'], 'bytes 2-4/10')


@override_settings(ACS_CONNECTION_STRING='endpoint=https://mail.example/;accesskey=' + base64.b64encode(b'key').decode(),
                   EMAIL_ENABLED=True, EMAIL_ALLOWED_RECIPIENTS=['ann@example.com'],
                   MAILERS={'default': {'BACKEND': 'console.mail.AzureEmailBackend'}})
class EmailTests(SimpleTestCase):
    def send(self, to, status=202):
        calls = []

        def answer(request):
            calls.append(request)
            return httpx.Response(status)
        message = EmailMultiAlternatives('Hi', 'Text', 'Attnd <noreply@mg.attnd.app>', to,
                                         headers={'Message-ID': '<abc-1@mg.attnd.app>', 'X-Attnd-Kind': 'receipt'})
        message.attach_alternative('<p>Text</p>', 'text/html')
        message.attach('invoice.pdf', b'%PDF', 'application/pdf')
        with mock.patch.object(azure, 'client', lambda: httpx.Client(transport=httpx.MockTransport(answer))):
            return message.send(), calls

    def test_what_azure_gets(self):
        sent, calls = self.send(['Ann <ann@example.com>', 'bob@example.com'])
        body = json.loads(calls[0].content)
        self.assertEqual(sent, 1)
        self.assertEqual(body['senderAddress'], 'noreply@mg.attnd.app')
        self.assertEqual(body['recipients']['to'], [{'address': 'ann@example.com', 'displayName': 'Ann'}])
        self.assertEqual(body['headers'], {'X-Attnd-Kind': 'receipt'})
        self.assertEqual(body['content']['html'], '<p>Text</p>')
        self.assertEqual(base64.b64decode(body['attachments'][0]['contentInBase64']), b'%PDF')
        self.assertEqual(calls[0].headers['Operation-Id'], 'abc-1')
        self.assertTrue(calls[0].headers['Authorization'].startswith('HMAC-SHA256 SignedHeaders='))

    def test_nobody_outside_the_allow_list(self):
        self.assertEqual(self.send(['bob@example.com']), (0, []))

    def test_a_refusal_raises(self):
        with self.assertRaises(httpx.HTTPStatusError):
            self.send(['ann@example.com'], status=400)


@override_settings(ACS_EVENTS_KEY='k3y')
class DeliveryReportTests(TestCase):
    def post(self, events, key='k3y'):
        return self.client.post(f'/email/azure/{key}/', json.dumps(events), content_type='application/json', secure=True)

    def test_validation_and_the_key(self):
        event = {'eventType': 'Microsoft.EventGrid.SubscriptionValidationEvent', 'data': {'validationCode': 'abc'}}
        self.assertEqual(self.post([event]).json(), {'validationResponse': 'abc'})
        self.assertEqual(self.post([event], key='wrong').status_code, 404)

    def test_a_report_moves_the_row_on(self):
        from platform_admin.models import EmailLog
        row = EmailLog.objects.create(kind='receipt', to='ann@example.com', subject='Hi', status='sent',
                                      message_id='abc-1@mg.attnd.app')
        self.post([{'eventType': 'Microsoft.Communication.EmailDeliveryReportReceived',
                    'data': {'messageId': 'abc-1', 'recipient': 'ann@example.com', 'status': 'Delivered'}}])
        row.refresh_from_db()
        self.assertEqual(row.status, EmailLog.DELIVERED)


class VisitorAddressTests(SimpleTestCase):
    def test_app_service_adds_a_port(self):
        for sent, ip in (('203.0.113.7:50123', '203.0.113.7'), ('1.1.1.1, 203.0.113.7:50123', '203.0.113.7'),
                         ('[2001:db8::1]:50123', '2001:db8::1'), ('2001:db8::1', '2001:db8::1'),
                         ('203.0.113.7', '203.0.113.7')):
            request = RequestFactory().get('/', headers={'X-Forwarded-For': sent})
            self.assertEqual(client_ip(request), ip, sent)


class EventNumbersTests(TestCase):
    def test_new_events_start_at_the_number(self):
        with mock.patch.dict(os.environ, {'FIRST_EVENT_ID': '1000'}):
            call_command('start_event_ids', stdout=io.StringIO())
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval(pg_get_serial_sequence('events_event', 'id'))")
            self.assertEqual(cursor.fetchone()[0], 1000)


class BootTests(SimpleTestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('azure_boot', Path(settings.BASE_DIR) / 'scripts/azure/boot.py')
        self.boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.boot)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.boot.STATE = Path(folder.name) / 'attnd'
        self.boot.say = lambda text: None

    def test_app_settings_win_over_the_stored_file(self):
        self.boot.private_write(self.boot.STATE / 'env.json', json.dumps({'ONE': 'stored', 'TWO': 'stored'}))
        self.assertEqual((self.boot.STATE / 'env.json').stat().st_mode & 0o777, 0o600)
        with mock.patch.dict(os.environ, {'ONE': 'setting'}):
            self.boot.load_settings()
            self.assertEqual((os.environ['ONE'], os.environ['TWO']), ('setting', 'stored'))

    def test_settings_left_off_are_blank_even_when_stored(self):
        self.boot.private_write(self.boot.STATE / 'env.json', json.dumps({'ONE': 'stored', 'TWO': 'stored'}))
        with mock.patch.dict(os.environ, {'LEAVE_OFF': 'ONE, THREE', 'THREE': 'setting'}):
            self.boot.load_settings()
            self.assertEqual([os.environ[k] for k in ('ONE', 'TWO', 'THREE')], ['', 'stored', ''])

    def test_settings_must_be_names_and_text(self):
        for raw in ('[]', '{}', '{"a b": "x"}', '{"A": 1}'):
            with self.assertRaises(ValueError):
                self.boot.valid_settings(raw)

    def test_the_release_steps_are_the_procfiles(self):
        line = next(x for x in (Path(settings.BASE_DIR) / 'Procfile').read_text().splitlines() if x.startswith('release:'))
        for _, command in self.boot.RELEASE:
            if command != 'start_event_ids':
                self.assertIn(f'manage.py {command.removesuffix(" -v0")}', line)
        self.assertEqual(line.count('manage.py'), len(self.boot.RELEASE) - 1)
