"""One public host: Azure's own address forwards to SITE_URL (attnd/middleware.py), and a refused form gets Attnd's
own page (console.views_auth.form_refused)."""
from django.test import Client, TestCase, override_settings

AZURE = 'attnd-prod-x.azurewebsites.net'


@override_settings(SITE_URL='https://attnd.app', ALLOWED_HOSTS=['attnd.app', AZURE], SECURE_SSL_REDIRECT=False)
class AzureAddressTests(TestCase):
    def get(self, path, host=AZURE):
        return self.client.get(path, secure=True, headers={'host': host})

    def test_pages_forward_with_path_and_query(self):
        r = self.get('/accounts/reset/MQ/set-password/?a=1')
        self.assertEqual((r.status_code, r['Location']), (302, 'https://attnd.app/accounts/reset/MQ/set-password/?a=1'))

    def test_health_and_well_known_answer_there(self):
        for path in ('/health/', '/.well-known/apple-app-site-association'):
            with self.subTest(path=path):
                self.assertEqual(self.get(path).status_code, 200)

    def test_posts_are_not_forwarded(self):
        r = self.client.post('/email/azure/wrong-key/', '[]', content_type='application/json', secure=True,
                             headers={'host': AZURE})
        self.assertNotIn(r.status_code, (301, 302))

    def test_our_own_host_stays(self):
        self.assertEqual(self.get('/accounts/login/', host='attnd.app').status_code, 200)

    @override_settings(SITE_URL=f'https://{AZURE}')
    def test_a_copy_without_a_name_of_its_own_stays(self):
        self.assertEqual(self.get('/accounts/login/').status_code, 200)


class RefusedFormTests(TestCase):
    def test_own_page(self):
        r = Client(enforce_csrf_checks=True).post('/accounts/login/', {'username': 'a', 'password': 'b'}, secure=True)
        self.assertContains(r, 'Please try that again', status_code=403)
        self.assertNotContains(r, 'DEBUG', status_code=403)
