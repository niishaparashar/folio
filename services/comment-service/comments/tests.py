from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken
import requests

from .models import Comment


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class CommentTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        token = AccessToken()
        token['user_id'] = '10'
        token['username'] = 'writer'
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(token))
        self.url = '/api/comments/'
        self.payload = {'post_id': 123, 'content': 'A comment', 'post_author_id': 999}

    def upstream(self, code=200, data=None):
        result = Mock(status_code=code)
        result.json.return_value = data if data is not None else {'id': 123, 'author_id': 20}
        return result

    @patch('comments.views.requests.get')
    @patch('comments.views.requests.post')
    def test_comment_author_and_recipient_use_trusted_data(self, notify, get):
        get.return_value = self.upstream()
        notify.return_value = Mock(status_code=201)
        with patch.dict('os.environ', {
                'INTERNAL_SERVICE_KEY': 'test-service-key',
                'AUTH_SERVICE_URL': 'http://auth:8001',
                'POST_SERVICE_URL': 'http://posts:8002',
        }):
            response = self.client.post(self.url, {**self.payload, 'author_id': 999}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        comment = Comment.objects.get()
        self.assertEqual(comment.author_id, 10)
        self.assertEqual(comment.author_username, 'writer')
        get.assert_called_once_with('http://posts:8002/api/posts/123/', timeout=(2, 3), allow_redirects=False)
        args, kwargs = notify.call_args
        self.assertEqual(args[0], 'http://auth:8001/api/auth/notifications/internal/')
        self.assertEqual(kwargs['json']['recipient_id'], 20)
        self.assertEqual(kwargs['json']['actor_id'], 10)
        self.assertEqual(kwargs['json']['comment_id'], comment.pk)
        self.assertEqual(kwargs['headers']['X-Internal-Service-Key'], 'test-service-key')

    @patch('comments.views.requests.get')
    @patch('comments.views.requests.post')
    def test_missing_post_rejected_and_orphan_comments_hidden(self, notify, get):
        get.return_value = self.upstream(404)
        response = self.client.post(self.url, self.payload, format='json')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Comment.objects.count(), 0)
        Comment.objects.create(post_id=123, author_id=10, author_username='writer', content='old')
        self.assertEqual(self.client.get('/api/comments/123/').status_code, 404)
        notify.assert_not_called()

    @patch('comments.views.requests.get')
    @patch('comments.views.requests.post')
    def test_post_service_failure_fails_closed(self, notify, get):
        for upstream in [self.upstream(500), self.upstream(200, {'id': 999, 'author_id': 20})]:
            get.return_value = upstream
            self.assertEqual(self.client.post(self.url, self.payload, format='json').status_code, 503)
        get.side_effect = requests.Timeout
        self.assertEqual(self.client.post(self.url, self.payload, format='json').status_code, 503)
        self.assertEqual(Comment.objects.count(), 0)
        notify.assert_not_called()

    @patch('comments.views.requests.get')
    @patch('comments.views.requests.post')
    def test_notification_failure_does_not_undo_comment(self, notify, get):
        get.return_value = self.upstream()
        notify.side_effect = requests.Timeout
        with patch.dict('os.environ', {'INTERNAL_SERVICE_KEY': 'test-service-key'}):
            self.assertEqual(self.client.post(self.url, self.payload, format='json').status_code, 201)
        self.assertEqual(Comment.objects.count(), 1)

    @patch('comments.views.requests.get')
    def test_anonymous_and_invalid_input_rejected_before_lookup(self, get):
        response = self.client.post(self.url, {**self.payload, 'content': '  '}, format='json')
        self.assertEqual(response.status_code, 400)
        self.client.credentials()
        self.assertEqual(self.client.post(self.url, self.payload, format='json').status_code, 401)
        self.assertEqual(self.client.post('/api/comments/notifications/internal/', {}, format='json').status_code, 404)
        get.assert_not_called()

    @patch('comments.views.requests.get')
    @patch('comments.views.requests.post')
    def test_public_comments_and_self_comment_without_notification(self, notify, get):
        get.return_value = self.upstream(data={'id': 123, 'author_id': 10})
        response = self.client.post(self.url, self.payload, format='json')
        self.assertEqual(response.status_code, 201)
        self.client.credentials()
        response = self.client.get('/api/comments/123/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['content'], 'A comment')
        notify.assert_not_called()
