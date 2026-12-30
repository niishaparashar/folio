from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import Follow, Notification, User


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AuthenticationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.password = 'Folio-Test!6zWFZ'
        self.owner = User.objects.create_user('owner@example.test', 'owner', self.password)
        self.other = User.objects.create_user('other@example.test', 'other', self.password)

    def login(self, user=None):
        user = user or self.owner
        response = self.client.post('/api/auth/login/', {'email': user.email, 'password': self.password}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['tokens']

    def test_registration_validates_password_and_hashes(self):
        data = {'email': 'new@example.test', 'username': 'new.user', 'password': '12345678'}
        rejected = self.client.post('/api/auth/register/', data, format='json')
        self.assertEqual(rejected.status_code, 400)
        self.assertFalse(User.objects.filter(email=data['email']).exists())
        data['password'] = 'NewAccount-B3akT2026!'
        created = self.client.post('/api/auth/register/', data, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        user = User.objects.get(email=data['email'])
        self.assertTrue(user.check_password(data['password']))
        self.assertNotEqual(user.password, data['password'])

    def test_registration_rejects_case_insensitive_duplicate_and_bad_username(self):
        res = self.client.post('/api/auth/register/', {
            'email': 'OWNER@example.test', 'username': 'new', 'password': self.password
        }, format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/auth/register/', {
            'email': 'safe@example.test', 'username': 'new/user', 'password': self.password
        }, format='json')
        self.assertEqual(res.status_code, 400)

    def test_refresh_rotates_and_replay_fails(self):
        tokens = self.login()
        rotated = self.client.post('/api/auth/token/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(rotated.status_code, 200, rotated.data)
        self.assertNotEqual(rotated.data['refresh'], tokens['refresh'])
        replay = self.client.post('/api/auth/token/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(replay.status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + rotated.data['access'])
        self.assertEqual(self.client.get('/api/auth/profile/').data['id'], self.owner.id)

    def test_logout_revokes_refresh_idempotently(self):
        tokens = self.login()
        for _ in range(2):
            res = self.client.post('/api/auth/logout/', {'refresh': tokens['refresh']}, format='json')
            self.assertEqual(res.status_code, 204)
        self.assertEqual(self.client.post('/api/auth/token/refresh/', {'refresh': tokens['refresh']}, format='json').status_code, 401)

    def test_refresh_rejects_inactive_or_deleted_user(self):
        tokens = self.login()
        self.owner.is_active = False
        self.owner.save(update_fields=['is_active'])
        req = {'refresh': tokens['refresh']}
        self.assertEqual(self.client.post('/api/auth/token/refresh/', req, format='json').status_code, 401)
        self.owner.delete()
        self.assertEqual(self.client.post('/api/auth/token/refresh/', req, format='json').status_code, 401)

    def test_wrong_token_type_rejected_and_login_throttled(self):
        tokens = self.login()
        res = self.client.post('/api/auth/token/refresh/', {'refresh': tokens['access']}, format='json')
        self.assertEqual(res.status_code, 401)
        for _ in range(9):
            self.assertEqual(self.client.post('/api/auth/login/', {
                'email': self.owner.email, 'password': 'wrong'
            }, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/auth/login/', {
            'email': self.owner.email, 'password': 'wrong'
        }, format='json').status_code, 429)

    def test_profile_is_private_and_follow_toggles(self):
        self.assertEqual(self.client.get('/api/auth/profile/').status_code, 401)
        response = self.client.get('/api/auth/users/owner/')
        self.assertNotIn('email', response.data)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + self.login()['access'])
        response = self.client.put('/api/auth/profile/', {
            'id': self.other.id, 'email': self.other.email, 'display_name': 'New Name'
        }, format='json')
        self.assertEqual(response.status_code, 200)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.display_name, 'New Name')
        self.assertNotEqual(self.owner.email, self.other.email)
        self.assertTrue(self.client.post('/api/auth/users/other/follow/').data['following'])
        self.assertFalse(self.client.post('/api/auth/users/other/follow/').data['following'])
        self.assertEqual(Follow.objects.count(), 0)


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class InternalNotificationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.recipient = User.objects.create_user('recipient@example.test', 'reader', 'SomeStrong!9Password')
        self.actor = User.objects.create_user('actor@example.test', 'writer', 'EvenStronger!1Password')
        self.url = '/api/auth/notifications/internal/'
        self.payload = {
            'recipient_id': self.recipient.id,
            'actor_id': self.actor.id,
            'notification_type': 'comment',
            'post_id': 123,
            'comment_id': 456,
        }

    def test_requires_service_key_and_rejects_bad_payload(self):
        with patch.dict('os.environ', {'INTERNAL_SERVICE_KEY': ''}):
            self.assertEqual(self.client.post(self.url, self.payload, format='json').status_code, 403)
        with patch.dict('os.environ', {'INTERNAL_SERVICE_KEY': 'disposable-internal-test-key'}):
            self.assertEqual(self.client.post(self.url, self.payload, format='json').status_code, 403)
            self.assertEqual(self.client.post(self.url, self.payload, format='json', HTTP_X_INTERNAL_SERVICE_KEY='wrong').status_code, 403)
            self.assertEqual(self.client.post(self.url, {**self.payload, 'post_id': -1}, format='json', HTTP_X_INTERNAL_SERVICE_KEY='disposable-internal-test-key').status_code, 400)
        self.assertEqual(Notification.objects.count(), 0)

    def test_internal_event_is_idempotent_and_visible_to_recipient_only(self):
        with patch.dict('os.environ', {'INTERNAL_SERVICE_KEY': 'disposable-internal-test-key'}):
            for expected in [201, 200]:
                result = self.client.post(self.url, {
                    **self.payload, 'actor_username': 'spoofed-name', 'message': 'fake message'
                }, format='json', HTTP_X_INTERNAL_SERVICE_KEY='disposable-internal-test-key')
                self.assertEqual(result.status_code, expected, result.data)
        self.assertEqual(Notification.objects.count(), 1)
        notification = Notification.objects.get()
        self.assertEqual(notification.actor_username, 'writer')
        self.assertEqual(notification.post_id, 123)
        self.client.force_authenticate(self.actor)
        self.assertEqual(self.client.get('/api/auth/notifications/').data['unread_count'], 0)
        self.client.post('/api/auth/notifications/read/')
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)
        self.client.force_authenticate(self.recipient)
        result = self.client.get('/api/auth/notifications/').data
        self.assertEqual(result['unread_count'], 1)
        self.assertEqual(result['notifications'][0]['post_id'], 123)
        self.client.post('/api/auth/notifications/read/')
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)
