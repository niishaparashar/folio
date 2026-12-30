from io import BytesIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Avatar, Follow, Notification, User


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



@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AvatarTests(TestCase):
    url = '/api/auth/profile/avatar/'
    owner_url = '/api/auth/users/owner/avatar/'
    other_url = '/api/auth/users/other/avatar/'

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.owner = User.objects.create_user('avatar-owner@example.test', 'owner', 'Strong-Owner!2026')
        self.other = User.objects.create_user('avatar-other@example.test', 'other', 'Strong-Other!2026')

    def authenticate(self, user):
        access = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + access)

    def image_file(self, image_format='PNG', color=(40, 110, 190), size=(32, 32), **options):
        buffer = BytesIO()
        Image.new('RGB', size, color).save(buffer, format=image_format, **options)
        return SimpleUploadedFile(
            'avatar.' + image_format.lower(), buffer.getvalue(),
            content_type='image/' + image_format.lower(),
        )

    def upload(self, upload=None, **fields):
        image = upload if upload is not None else self.image_file()
        return self.client.post(self.url, {'image': image, **fields}, format='multipart')

    def test_existing_users_have_null_avatar_and_public_image_is_absent(self):
        response = self.client.get('/api/auth/users/owner/')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data['avatar_url'])
        self.assertNotIn('email', response.data)
        self.assertEqual(self.client.get(self.owner_url).status_code, 404)
        self.assertEqual(self.upload().status_code, 401)
        self.assertEqual(self.client.delete(self.url).status_code, 401)
        self.authenticate(self.owner)
        self.assertIsNone(self.client.get('/api/auth/profile/').data['avatar_url'])
        self.assertEqual(Avatar.objects.count(), 0)

    def test_jpeg_is_resized_oriented_and_reencoded_without_metadata(self):
        self.authenticate(self.owner)
        exif = Image.Exif()
        exif[274] = 6  # rotate 90 degrees clockwise
        exif[270] = 'private description'
        result = self.upload(self.image_file('JPEG', size=(1200, 600), exif=exif))
        self.assertEqual(result.status_code, 200, result.data)
        versioned_url = result.data['avatar_url']
        self.assertTrue(versioned_url.startswith(self.owner_url + '?v='))
        self.assertEqual(Avatar.objects.count(), 1)

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get('/api/auth/profile/')
            self.assertEqual(response.data['avatar_url'], versioned_url)
        # Ordinary profile requests fetch a revision, not the binary column.
        self.assertFalse(any('"auth_app_avatar"."image"' in query['sql'] for query in queries))

        self.client.credentials()
        profile = self.client.get('/api/auth/users/owner/')
        self.assertEqual(profile.data['avatar_url'], versioned_url)
        image_response = self.client.get(versioned_url, HTTP_ACCEPT='image/webp')
        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(image_response['Content-Type'], 'image/webp')
        self.assertEqual(image_response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', image_response['Cache-Control'])
        self.assertEqual(bytes(Avatar.objects.get(user=self.owner).image), image_response.content)
        with Image.open(BytesIO(image_response.content)) as decoded:
            self.assertEqual(decoded.format, 'WEBP')
            self.assertEqual(decoded.size, (256, 512))
            self.assertFalse(decoded.getexif())
            self.assertNotIn('exif', decoded.info)
            self.assertNotIn('xmp', decoded.info)
            self.assertNotIn('icc_profile', decoded.info)

    def test_png_and_webp_replace_remove_without_cross_account_mutation(self):
        self.authenticate(self.owner)
        first = self.upload(self.image_file('PNG'))
        self.assertEqual(first.status_code, 200)
        initial = bytes(Avatar.objects.get(user=self.owner).image)
        second = self.upload(self.image_file('WEBP', color=(225, 30, 20)))
        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(first.data['avatar_url'], second.data['avatar_url'])
        replacement = bytes(Avatar.objects.get(user=self.owner).image)
        self.assertNotEqual(initial, replacement)
        self.assertEqual(Avatar.objects.count(), 1)

        self.authenticate(self.other)
        response = self.upload(self.image_file('PNG', color=(20, 210, 50)),
                               user_id=self.owner.id, username=self.owner.username)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['avatar_url'].startswith(self.other_url + '?v='))
        self.assertEqual(bytes(Avatar.objects.get(user=self.owner).image), replacement)
        self.assertEqual(Avatar.objects.count(), 2)

        response = self.client.delete(self.url, {'user_id': self.owner.id}, format='multipart')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'avatar_url': None})
        self.assertEqual(self.client.get(self.other_url).status_code, 404)
        self.assertEqual(self.client.get(self.owner_url).content, replacement)

        self.authenticate(self.owner)
        self.assertEqual(self.client.delete(self.url).data, {'avatar_url': None})
        self.assertEqual(self.client.delete(self.url).data, {'avatar_url': None})
        self.assertEqual(self.client.get(self.owner_url).status_code, 404)
        self.assertIsNone(self.client.get('/api/auth/profile/').data['avatar_url'])
        self.assertEqual(Avatar.objects.count(), 0)

    def test_invalid_and_unsafe_files_do_not_replace_existing_avatar(self):
        self.authenticate(self.owner)
        self.assertEqual(self.upload().status_code, 200)
        previous = bytes(Avatar.objects.get(user=self.owner).image)
        malicious = SimpleUploadedFile('payload.png', b'<svg onload="alert(1)"></svg>', content_type='image/png')
        self.assertEqual(self.upload(malicious).status_code, 400)
        self.assertEqual(self.upload(self.image_file('GIF')).status_code, 400)
        malformed = SimpleUploadedFile('broken.png', self.image_file().read()[:25], content_type='image/png')
        self.assertEqual(self.upload(malformed).status_code, 400)
        huge = SimpleUploadedFile('huge.png', b'x' * (5 * 1024 * 1024 + 1), content_type='image/png')
        self.assertEqual(self.upload(huge).status_code, 413)
        self.assertEqual(bytes(Avatar.objects.get(user=self.owner).image), previous)

    def test_animated_and_excessive_decoded_pixel_count_are_rejected(self):
        self.authenticate(self.owner)
        buffer = BytesIO()
        frames = [Image.new('RGB', (16, 16), 'red'), Image.new('RGB', (16, 16), 'blue')]
        frames[0].save(buffer, format='PNG', save_all=True, append_images=frames[1:], duration=100, loop=0)
        animation = SimpleUploadedFile('animated.png', buffer.getvalue(), content_type='image/png')
        self.assertEqual(self.upload(animation).status_code, 400)
        large_buffer = BytesIO()
        Image.new('1', (4001, 4001)).save(large_buffer, format='PNG')
        excessive = SimpleUploadedFile('large.png', large_buffer.getvalue(), content_type='image/png')
        self.assertLess(excessive.size, 5 * 1024 * 1024)
        self.assertEqual(self.upload(excessive).status_code, 400)
        self.assertFalse(Avatar.objects.exists())

    def test_profile_avatar_url_is_read_only_and_upload_throttle_is_per_user(self):
        self.authenticate(self.owner)
        result = self.client.put('/api/auth/profile/', {'avatar_url': self.other_url}, format='json')
        self.assertEqual(result.status_code, 200)
        self.assertIsNone(result.data['avatar_url'])
        for _ in range(10):
            self.assertEqual(self.upload().status_code, 200)
        self.assertEqual(self.upload().status_code, 429)
        self.authenticate(self.other)
        self.assertEqual(self.upload().status_code, 200)
        # DELETE is not subject to the upload-only rate limit.
        self.authenticate(self.owner)
        self.assertEqual(self.client.delete(self.url).status_code, 200)
        self.assertTrue(Avatar.objects.filter(user=self.other).exists())
