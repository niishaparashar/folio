from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from .models import Draft, Like, Notification, Post


def token(user_id, username):
    access = AccessToken()
    access['user_id'] = user_id
    access['username'] = username
    return str(access)


class PostAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = token(1, 'owner')
        self.reader = token(2, 'reader')
        self.post = Post.objects.create(
            author_id=1, author_username='owner', title='Database internals',
            content='How storage engines work. ' * 50,
        )

    def login_as(self, access=None):
        self.client.credentials(**({'HTTP_AUTHORIZATION': f'Bearer {access}'} if access else {}))

    def test_anonymous_mutations_return_401_and_other_users_cannot_edit(self):
        url = f'/api/posts/{self.post.pk}/'
        self.assertEqual(self.client.delete(url).status_code, 401)
        self.assertEqual(self.client.patch(url, {'title': 'Unauthorised'}, format='json').status_code, 401)
        self.login_as(self.reader)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.assertEqual(self.client.patch(url, {'title': 'Unauthorised'}, format='json').status_code, 403)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'Database internals')

    def test_owner_edit_and_delete_preserve_author_identity(self):
        self.login_as(self.owner)
        url = f'/api/posts/{self.post.pk}/'
        response = self.client.patch(url, {
            'title': 'New title', 'content': 'Updated article',
            'tags': ['Python', '  python ', 'Systems'],
            'author_id': 99, 'author_username': 'impostor',
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['author_id'], 1)
        self.assertEqual(response.data['author_username'], 'owner')
        self.assertEqual(response.data['tags'], ['python', 'systems'])
        self.assertEqual(response.data['content'], 'Updated article')
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())

    def test_public_feed_pagination_excerpt_search_tag_and_like_state(self):
        for i in range(25):
            Post.objects.create(author_id=2, author_username='reader',
                                title=f'Sample {i}', content='x' * 1000)
        Like.objects.create(post=self.post, user_id=2)
        self.login_as(self.owner)
        response = self.client.patch(f'/api/posts/{self.post.pk}/',
                                     {'tags': ['Database', 'Systems']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.login_as(self.reader)
        response = self.client.get('/api/posts/', {'page_size': 10})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['count'], 26)
        self.assertEqual(len(response.data['results']), 10)
        self.assertIsNotNone(response.data['next'])
        response = self.client.get('/api/posts/', {'author': 'owner', 'search': 'storage', 'tag': 'DATABASE'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['count'], 1)
        item = response.data['results'][0]
        self.assertEqual(item['id'], self.post.pk)
        self.assertNotIn('content', item)
        self.assertLessEqual(len(item['excerpt']), 181)
        self.assertTrue(item['excerpt'].endswith('…'))
        self.assertTrue(item['is_liked'])
        self.assertEqual(item['likes_count'], 1)
        self.assertEqual(item['tags'], ['database', 'systems'])
        self.assertEqual(self.client.get('/api/posts/', {'search': 'systems'}).data['count'], 1)
        detail = self.client.get(f'/api/posts/{self.post.pk}/')
        self.assertEqual(detail.data['content'], self.post.content)
        self.login_as()
        self.assertFalse(self.client.get('/api/posts/', {'author': 'owner'}).data['results'][0]['is_liked'])

    def test_feed_query_count_does_not_scale_per_post(self):
        for i in range(30):
            p = Post.objects.create(author_id=1, author_username='owner', title=str(i), content='x' * 800)
            Like.objects.create(post=p, user_id=2)
        self.login_as(self.reader)
        with CaptureQueriesContext(connection) as small:
            self.assertEqual(self.client.get('/api/posts/', {'page_size': 1}).status_code, 200)
        with CaptureQueriesContext(connection) as large:
            self.assertEqual(self.client.get('/api/posts/', {'page_size': 30}).status_code, 200)
        self.assertEqual(len(small), len(large), [q['sql'] for q in large])
        self.assertLessEqual(len(large), 4)

    def test_like_set_is_idempotent_and_notifications_owner_only(self):
        # A 255-character title would overflow notification.message without truncation on PostgreSQL.
        self.post.title = 'x' * 255
        self.post.save()
        url = f'/api/posts/{self.post.pk}/like/'
        self.login_as(self.reader)
        for _ in range(2):
            response = self.client.post(url, {'liked': True}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data, {'liked': True, 'likes_count': 1})
        self.assertEqual(Notification.objects.filter(recipient_id=1).count(), 1)
        self.assertLessEqual(len(Notification.objects.get(recipient_id=1).message), 255)
        self.client.post('/api/posts/notifications/read/', {}, format='json')
        self.assertFalse(Notification.objects.get(recipient_id=1).is_read)
        response = self.client.post(url, {'liked': False}, format='json')
        self.assertFalse(response.data['liked'])
        self.assertEqual(response.data['likes_count'], 0)
        self.login_as(self.owner)
        self.assertEqual(self.client.get('/api/posts/notifications/').data['unread_count'], 1)
        self.assertEqual(self.client.post('/api/posts/notifications/read/', {}, format='json').status_code, 200)
        self.assertEqual(self.client.get('/api/posts/notifications/').data['unread_count'], 0)

    def test_drafts_private_edit_publish_and_publish_validation(self):
        self.login_as(self.owner)
        response = self.client.post('/api/posts/drafts/', {}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        pk = response.data['id']
        detail = f'/api/posts/drafts/{pk}/'
        publish = detail + 'publish/'
        self.assertEqual(self.client.post(publish, {}, format='json').status_code, 400)
        self.assertTrue(Draft.objects.filter(pk=pk).exists())
        response = self.client.patch(detail, {'title': 'Private draft', 'content': 'My private draft',
                                              'tags': ['New tag']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.get('/api/posts/drafts/').data[0]['title'], 'Private draft')
        self.login_as(self.reader)
        self.assertEqual(self.client.get('/api/posts/drafts/').data, [])
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.patch(detail, {'content': 'Changed'}, format='json').status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.assertEqual(self.client.post(publish, {}, format='json').status_code, 404)
        self.login_as()
        self.assertEqual(self.client.get('/api/posts/drafts/').status_code, 401)
        self.assertEqual(self.client.get('/api/posts/', {'search': 'Private draft'}).data['count'], 0)
        self.login_as(self.owner)
        result = self.client.post(publish, {}, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data['content'], 'My private draft')
        self.assertEqual(result.data['tags'], ['new tag'])
        self.assertFalse(Draft.objects.filter(pk=pk).exists())
        self.assertEqual(self.client.post(publish, {}, format='json').status_code, 404)
        self.login_as()
        self.assertEqual(self.client.get('/api/posts/', {'search': 'Private draft'}).data['count'], 1)

    def test_post_input_validation_and_draft_update(self):
        self.login_as(self.owner)
        url = '/api/posts/create/'
        for data in [
            {'title': 'x', 'content': '   '},
            {'title': 'x', 'content': 'x'*100_001},
            {'title': 'x', 'content': 'x', 'tags': ['x']*9},
        ]:
            self.assertEqual(self.client.post(url, data, format='json').status_code, 400)
        response = self.client.post(url, {'title': 'A post', 'content': 'Body', 'tags': ['Go']},
                                    format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['tags'], ['go'])

    def test_wrong_bearer_header_does_not_raise_server_error(self):
        self.client.credentials(HTTP_AUTHORIZATION='Basic dXNlcjpwYXNz')
        self.assertEqual(self.client.get('/api/posts/').status_code, 200)
        self.assertEqual(self.client.post('/api/posts/create/', {}, format='json').status_code, 401)
