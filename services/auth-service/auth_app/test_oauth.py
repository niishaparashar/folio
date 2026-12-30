import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .models import OAuthAttempt, OAuthIdentity, User
from .oauth_providers import ProviderError, exchange_identity, google_identity, origin


BASE = '/api/auth/oauth/'
ORIGIN = 'http://localhost:5173'
ENV = {
    'FOLIO_OAUTH_ORIGIN': ORIGIN,
    'GOOGLE_OAUTH_CLIENT_ID': 'google-test-id',
    'GOOGLE_OAUTH_CLIENT_SECRET': 'google-test-secret',
    'GITHUB_OAUTH_CLIENT_ID': 'github-test-id',
    'GITHUB_OAUTH_CLIENT_SECRET': 'github-test-secret',
}


@override_settings(SESSION_COOKIE_SECURE=False, SECURE_SSL_REDIRECT=False)
class OAuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.environment = patch.dict('os.environ', ENV)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.client = APIClient()

    def begin(self, provider='google', mode='login', client=None):
        client = client or self.client
        response = client.post(BASE + provider + '/start/', {'mode': mode}, format='json', HTTP_ORIGIN=ORIGIN)
        self.assertEqual(response.status_code, 200, response.data)
        cookie = response.cookies['folio_oauth_attempt']
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        params = parse_qs(urlsplit(response.data['authorization_url']).query)
        self.assertEqual(params['redirect_uri'], [ORIGIN + BASE + provider + '/callback/'])
        self.assertEqual(params['code_challenge_method'], ['S256'])
        return params['state'][0], cookie.value

    def callback(self, state, provider='google', subject='42', email='new@example.test', client=None):
        client = client or self.client
        with patch('auth_app.oauth_views.exchange_identity', return_value=(subject, email)) as mocked:
            response = client.get(BASE + provider + '/callback/', {'state': state, 'code': 'provider-code'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/oauth/complete?result=ready')
        self.assertTrue(mocked.called)
        self.assertNotIn('provider-code', response['Location'])
        return response

    def complete(self, username='', client=None):
        return (client or self.client).post(BASE + 'exchange/', {'username': username}, format='json', HTTP_ORIGIN=ORIGIN)

    def login_as(self, user):
        token = RefreshToken.for_user(user)
        token['username'] = user.username
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(token.access_token))

    def test_config_missing_and_origin_protection(self):
        response = self.client.get(BASE + 'config/')
        self.assertEqual(response.data['providers'], {'google': True, 'github': True})
        bad = self.client.post(BASE + 'google/start/', {'mode': 'login'}, format='json', HTTP_ORIGIN='https://attacker.test')
        self.assertEqual(bad.status_code, 403)
        with patch.dict('os.environ', {'GOOGLE_OAUTH_CLIENT_SECRET': ''}):
            self.assertFalse(self.client.get(BASE + 'config/').data['providers']['google'])
            self.assertEqual(self.client.post(BASE + 'google/start/', {'mode': 'login'}, format='json', HTTP_ORIGIN=ORIGIN).status_code, 503)
        with patch.dict('os.environ', {'FOLIO_OAUTH_ORIGIN': 'http://public.example.test'}):
            self.assertEqual(origin(), '')

    def test_google_signup_signin_and_replay(self):
        state, browser = self.begin()
        self.callback(state)
        self.assertTrue(self.complete().data['choose_username'])
        self.assertEqual(User.objects.count(), 0)
        created = self.complete('reader_one')
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created.data['user']['username'], 'reader_one')
        self.assertTrue(created.data['tokens']['access'])
        user = User.objects.get(username='reader_one')
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.display_name, '')
        self.assertEqual(OAuthIdentity.objects.get(user=user).subject, '42')
        self.client.cookies['folio_oauth_attempt'] = browser
        self.assertEqual(self.complete().status_code, 400)
        state, _ = self.begin()
        self.callback(state, email='changed@example.test')
        again = self.complete()
        self.assertEqual(again.data['user']['id'], user.pk)
        self.assertEqual(User.objects.count(), 1)

    def test_callback_wrong_state_cookie_provider_and_expiration(self):
        state, _ = self.begin()
        for client, url, params in [
            (APIClient(), BASE + 'google/callback/', {'state': state, 'code': 'x'}),
            (self.client, BASE + 'google/callback/', {'state': 'wrong', 'code': 'x'}),
            (self.client, BASE + 'github/callback/', {'state': state, 'code': 'x'}),
        ]:
            with patch('auth_app.oauth_views.exchange_identity') as mocked:
                response = client.get(url, params)
                self.assertTrue(response['Location'].startswith('/oauth/complete?result=failed&provider='))
                mocked.assert_not_called()
        OAuthAttempt.objects.update(expires_at=timezone.now())
        with patch('auth_app.oauth_views.exchange_identity') as mocked:
            response = self.client.get(BASE + 'google/callback/', {'state': state, 'code': 'x'})
            self.assertTrue(response['Location'].startswith('/oauth/complete?result=failed&provider='))
            mocked.assert_not_called()

    def test_callback_one_use_and_failed_provider(self):
        state, _ = self.begin()
        self.callback(state)
        with patch('auth_app.oauth_views.exchange_identity') as mocked:
            again = self.client.get(BASE + 'google/callback/', {'state': state, 'code': 'replay'})
            self.assertIn('reason=browser_state', again['Location'])
            mocked.assert_not_called()
        state, _ = self.begin()
        with patch('auth_app.oauth_views.exchange_identity', side_effect=ProviderError()):
            failed = self.client.get(BASE + 'google/callback/', {'state': state, 'code': 'x'})
        self.assertIn('reason=provider_response', failed['Location'])
        self.assertEqual(self.complete().status_code, 400)

    def test_existing_email_requires_existing_password_or_explicit_existing_session(self):
        owner = User.objects.create_user('registered@example.test', 'owner', 'VeryStrong#Password123')
        state, _ = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertTrue(self.complete('newname').data['confirm_password'])
        self.assertEqual(OAuthIdentity.objects.count(), 0)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(self.client.post(BASE + 'exchange/', {'password': 'wrong'}, format='json', HTTP_ORIGIN=ORIGIN).status_code, 400)
        self.assertFalse(OAuthIdentity.objects.exists())
        self.assertTrue(self.complete().data['confirm_password'])
        self.login_as(owner)
        state, _ = self.begin('github', mode='link')
        self.callback(state, provider='github', email=owner.email)
        result = self.complete()
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['linked'], 'github')
        self.assertNotIn('tokens', result.data)
        self.assertEqual(OAuthIdentity.objects.get(provider='github').user_id, owner.pk)
        self.assertTrue(User.objects.get(pk=owner.pk).check_password('VeryStrong#Password123'))
        self.assertEqual(self.client.get(BASE + 'config/').data['linked'], ['github'])
        self.client.credentials()
        state, _ = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertEqual(self.complete().data['user']['id'], owner.pk)

    def test_existing_account_password_recovers_same_oauth_attempt(self):
        owner = User.objects.create_user('registered@example.test', 'owner', 'VeryStrong#Password123')
        state, browser = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertEqual(self.complete().data, {'confirm_password': True, 'provider': 'github'})
        self.assertEqual(OAuthAttempt.objects.get().link_user_id, owner.pk)
        result = self.client.post(BASE + 'exchange/', {'password': 'VeryStrong#Password123'}, format='json', HTTP_ORIGIN=ORIGIN)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['user']['id'], owner.pk)
        self.assertEqual(OAuthIdentity.objects.get().user_id, owner.pk)
        self.assertEqual(User.objects.count(), 1)
        self.client.cookies['folio_oauth_attempt'] = browser
        self.assertEqual(self.client.post(BASE + 'exchange/', {'password': 'VeryStrong#Password123'}, format='json', HTTP_ORIGIN=ORIGIN).status_code, 400)
        state, _ = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertEqual(self.complete().data['user']['id'], owner.pk)

    @override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
    def test_password_proof_shares_normal_login_throttle(self):
        owner = User.objects.create_user('registered@example.test', 'owner', 'VeryStrong#Password123')
        state, _ = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertTrue(self.complete().data['confirm_password'])
        for _ in range(9):
            response = self.client.post(BASE + 'exchange/', {'password': 'wrong'}, format='json', HTTP_ORIGIN=ORIGIN)
            self.assertEqual(response.status_code, 400)
        ordinary = self.client.post('/api/auth/login/', {'email': owner.email, 'password': 'wrong'}, format='json')
        self.assertEqual(ordinary.status_code, 400)
        proof = self.client.post(BASE + 'exchange/', {'password': 'VeryStrong#Password123'}, format='json', HTTP_ORIGIN=ORIGIN)
        self.assertEqual(proof.status_code, 429)
        self.assertFalse(OAuthIdentity.objects.exists())

    def test_password_proof_does_not_bind_oauth_only_or_conflicting_account(self):
        owner = User.objects.create_user('registered@example.test', 'owner', None)
        state, _ = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertEqual(self.complete().status_code, 409)
        owner.set_password('VeryStrong#Password123')
        owner.save(update_fields=['password'])
        state, _ = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertTrue(self.complete().data['confirm_password'])
        OAuthIdentity.objects.create(user=owner, provider='github', subject='different')
        result = self.client.post(BASE + 'exchange/', {'password': 'VeryStrong#Password123'}, format='json', HTTP_ORIGIN=ORIGIN)
        self.assertEqual(result.status_code, 409)
        self.assertEqual(OAuthIdentity.objects.get().subject, 'different')

    def test_password_proof_rechecks_bound_account_email(self):
        owner = User.objects.create_user('registered@example.test', 'owner', 'VeryStrong#Password123')
        state, _ = self.begin('github')
        self.callback(state, provider='github', email=owner.email)
        self.assertTrue(self.complete().data['confirm_password'])
        owner.email = 'changed@example.test'
        owner.save(update_fields=['email'])
        User.objects.create_user('registered@example.test', 'different_owner', 'VeryStrong#Password123')
        result = self.client.post(BASE + 'exchange/', {'password': 'VeryStrong#Password123'}, format='json', HTTP_ORIGIN=ORIGIN)
        self.assertEqual(result.status_code, 409)
        self.assertFalse(OAuthIdentity.objects.exists())

    def test_callback_logs_only_safe_categories(self):
        state, _ = self.begin()
        with patch('auth_app.oauth_views.exchange_identity', side_effect=ProviderError('provider_configuration')):
            with self.assertLogs('auth_app.oauth_views', level='WARNING') as logs:
                response = self.client.get(BASE + 'google/callback/', {'state': state, 'code': 'private-code'})
        self.assertEqual(response['Location'], '/oauth/complete?result=failed&provider=google&reason=provider_configuration')
        self.assertNotIn('private-code', '\n'.join(logs.output))
        self.assertNotIn(state, '\n'.join(logs.output))
        self.assertIn('category=provider_configuration', '\n'.join(logs.output))

    def test_linking_requires_same_authenticated_account_and_cannot_steal_subject(self):
        owner = User.objects.create_user('owner@example.test', 'owner', 'VeryStrong#Password123')
        other = User.objects.create_user('other@example.test', 'other', 'VeryStrong#Password123')
        self.login_as(owner)
        state, _ = self.begin(mode='link')
        self.callback(state)
        self.login_as(other)
        self.assertEqual(self.complete().status_code, 403)
        self.assertFalse(OAuthIdentity.objects.exists())
        OAuthIdentity.objects.create(user=other, provider='google', subject='42')
        self.login_as(owner)
        state, _ = self.begin(mode='link')
        self.callback(state)
        self.assertEqual(self.complete().status_code, 409)
        self.assertEqual(OAuthIdentity.objects.get(provider='google').user_id, other.pk)

    def test_github_only_verified_primary_email(self):
        items = [
            {'access_token': 'provider-access-token'},
            {'id': 123},
            [{'email': 'no@example.test', 'primary': True, 'verified': False}],
        ]
        with patch('auth_app.oauth_providers.request_json', side_effect=items):
            with self.assertRaises(ProviderError):
                exchange_identity('github', 'code', 'verifier', 'nonce')
        items[-1] = [{'email': 'YES@example.test', 'primary': True, 'verified': True}]
        with patch('auth_app.oauth_providers.request_json', side_effect=items):
            self.assertEqual(exchange_identity('github', 'code', 'verifier', 'nonce'), ('123', 'yes@example.test'))

    def test_google_signature_audience_nonce_and_verified_email(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        claims = {
            'sub': '123', 'email': 'reader@example.test', 'email_verified': True,
            'nonce': 'nonce', 'iss': 'https://accounts.google.com', 'aud': 'google-test-id',
            'exp': int(time.time()) + 120, 'iat': int(time.time()),
        }
        def signed(overrides={}):
            return jwt.encode({**claims, **overrides}, key, algorithm='RS256')
        with patch('auth_app.oauth_providers.GOOGLE_KEYS.get_signing_key_from_jwt') as jwk:
            jwk.return_value.key = key.public_key()
            self.assertEqual(google_identity(signed(), 'google-test-id', 'nonce'), ('123', 'reader@example.test'))
            self.assertEqual(google_identity(signed({'email_verified': 'true'}), 'google-test-id', 'nonce'), ('123', 'reader@example.test'))
            for overrides in [
                {'email_verified': False}, {'email_verified': 'false'}, {'email_verified': 1}, {'nonce': 'wrong'}, {'aud': 'wrong'}, {'iss': 'https://attacker.test'},
                {'exp': int(time.time()) - 60},
            ]:
                with self.assertRaises(ProviderError):
                    google_identity(signed(overrides), 'google-test-id', 'nonce')
            wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            with self.assertRaises(ProviderError):
                google_identity(jwt.encode(claims, wrong_key, algorithm='RS256'), 'google-test-id', 'nonce')
