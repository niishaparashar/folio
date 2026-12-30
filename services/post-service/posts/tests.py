from io import BytesIO
from uuid import uuid4

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from PIL import Image
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from .image_assets import MAX_IMAGE_BYTES
from .models import Draft, Like, Notification, Post, PostImage, Tag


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

    def test_anonymous_deletion_returns_401_and_other_users_cannot_delete(self):
        url = f'/api/posts/{self.post.pk}/'
        self.assertEqual(self.client.delete(url).status_code, 401)
        self.login_as(self.reader)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'Database internals')

    def test_published_post_is_immutable_for_every_account_but_owner_can_delete(self):
        url = f'/api/posts/{self.post.pk}/'
        original_content = self.post.content
        changes = {'title': 'New title', 'content': 'Updated article',
                   'tags': ['Python'], 'author_id': 99, 'author_username': 'impostor'}
        for account in (self.owner, self.reader):
            self.login_as(account)
            self.assertEqual(self.client.patch(url, changes, format='json').status_code, 405)
            self.assertEqual(self.client.put(url, changes, format='json').status_code, 405)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'Database internals')
        self.assertEqual(self.post.content, original_content)
        self.assertEqual(self.post.author_id, 1)
        self.assertEqual(self.post.author_username, 'owner')
        self.assertFalse(self.post.tags.exists())
        self.login_as(self.owner)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())

    def test_public_feed_pagination_excerpt_search_tag_and_like_state(self):
        for i in range(25):
            Post.objects.create(author_id=2, author_username='reader',
                                title=f'Sample {i}', content='x' * 1000)
        Like.objects.create(post=self.post, user_id=2)
        self.post.tags.set([Tag.objects.create(name='database'), Tag.objects.create(name='systems')])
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

    def test_feed_preview_strips_markdown_and_shows_only_published_image(self):
        self.login_as(self.owner)
        image = PostImage.objects.create(owner_id=1, data=b'test')
        path = f'/api/posts/images/{image.pk}/'
        content = f'![Image]({path})\n\n# Heading\n\n**Bold** and *italic* [label](https://example.org).\n\n- List item'
        draft = self.client.post('/api/posts/drafts/', {'title': 'Preview test', 'content': content}, format='json')
        self.assertEqual(draft.status_code, 201, draft.data)
        self.assertEqual(self.client.get('/api/posts/drafts/').data[0]['excerpt'],
                         'Heading Bold and italic label. List item')
        self.assertEqual(self.client.get('/api/posts/', {'search': 'Preview test'}).data['count'], 0)
        published = self.client.post(f"/api/posts/drafts/{draft.data['id']}/publish/", {}, format='json')
        self.assertEqual(published.status_code, 201, published.data)
        self.login_as()
        item = self.client.get('/api/posts/', {'search': 'Preview test'}).data['results'][0]
        self.assertEqual(item['excerpt'], 'Heading Bold and italic label. List item')
        self.assertEqual(item['thumbnail_url'], path)
        self.assertEqual(self.client.get(f"/api/posts/{published.data['id']}/").data['content'], content)
        no_image = Post.objects.create(author_id=1, author_username='owner', title='External image',
                                       content='![External](https://example.org/image.png)\n\nText')
        item = self.client.get('/api/posts/', {'search': no_image.title}).data['results'][0]
        self.assertEqual(item['excerpt'], 'Text')
        self.assertIsNone(item['thumbnail_url'])

    def test_preview_backfill_preserves_existing_post_content_and_timestamps(self):
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps

        post = Post.objects.create(author_id=1, author_username='owner',
                                   title='Existing article', content='# Existing heading\n\n**Old text**')
        Post.objects.filter(pk=post.pk).update(excerpt='', preview_image_id=None)
        migration = import_module('posts.migrations.0006_post_preview')
        migration.populate_previews(apps, SimpleNamespace(connection=connection))
        original = (post.content, post.updated_at)
        post.refresh_from_db()
        self.assertEqual(post.excerpt, 'Existing heading Old text')
        self.assertEqual((post.content, post.updated_at), original)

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



def make_image(kind='PNG', size=(24, 16), mode='RGB', color='red', **options):
    output = BytesIO()
    with Image.new(mode, size, color) as image:
        image.save(output, format=kind, **options)
    return output.getvalue()


class PostImageAPITests(TestCase):
    upload_url = '/api/posts/images/'

    def setUp(self):
        self.client = APIClient()
        self.owner = token(91, 'image-owner')
        self.reader = token(92, 'image-reader')
        # The per-account upload throttle has a cache lifetime across test cases.
        # Reset only these disposable test-account keys, not unrelated throttles.
        cache.delete_many([
            f'throttle_{scope}_{user_id}'
            for scope in ('user', 'post_image_upload') for user_id in (91, 92)
        ])

    def login_as(self, access=None):
        self.client.credentials(**({'HTTP_AUTHORIZATION': f'Bearer {access}'} if access else {}))

    def upload(self, raw=None, name='image.png', content_type='image/png'):
        raw = make_image() if raw is None else raw
        return self.client.post(self.upload_url, {
            'image': SimpleUploadedFile(name, raw, content_type=content_type),
        }, format='multipart')

    def create_post(self, content, title='Article'):
        return self.client.post('/api/posts/create/', {'title': title, 'content': content}, format='json')

    def image_reference(self, url):
        return f'![Illustration]({url})'

    def assert_private(self, url):
        for access in (None, self.reader):
            self.login_as(access)
            result = self.client.get(url)
            self.assertEqual(result.status_code, 404)
            self.assertEqual(result['Cache-Control'], 'no-store')
        self.login_as(self.owner)
        self.assertEqual(self.client.get(url).status_code, 200)

    def assert_public(self, url):
        for access in (None, self.reader):
            self.login_as(access)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'image/webp')
            self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(response['Cache-Control'], 'no-store')
            self.assertIn('Authorization', response.get('Vary', ''))

    def test_authentication_and_owner_only_access(self):
        self.assertEqual(self.upload().status_code, 401)
        self.login_as(self.owner)
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.data)
        url = response.data['url']
        self.assertEqual(url, f'/api/posts/images/{response.data["id"]}/')
        self.assertTrue(PostImage.objects.filter(pk=response.data['id'], owner_id=91).exists())
        self.assert_private(url)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer invalid-token')
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login_as(self.owner)
        self.assertEqual(self.client.get(f'/api/posts/images/{uuid4()}/').status_code, 404)

    def test_resized_reencoded_orientation_and_metadata_removed(self):
        self.login_as(self.owner)
        exif = Image.Exif()
        exif[274] = 6  # rotate the image to portrait orientation
        exif[271] = 'private camera metadata'
        response = self.upload(
            make_image('JPEG', size=(2400, 1000), exif=exif),
            name='photo.jpg', content_type='image/jpeg',
        )
        self.assertEqual(response.status_code, 201, response.data)
        result = self.client.get(response.data['url'])
        self.assertEqual(result['Content-Type'], 'image/webp')
        with Image.open(BytesIO(result.content)) as clean:
            clean.load()
            self.assertEqual(clean.format, 'WEBP')
            self.assertEqual(max(clean.size), 1920)
            self.assertGreater(clean.height, clean.width)
            self.assertFalse(clean.getexif())
            self.assertFalse(clean.info.get('icc_profile'))
            self.assertFalse(clean.info.get('xmp'))
        # Both other allowed encodings work, and transparent PNG stays transparent.
        response = self.upload(make_image(mode='RGBA', color=(10, 20, 30, 0)))
        self.assertEqual(response.status_code, 201, response.data)
        data = self.client.get(response.data['url']).content
        with Image.open(BytesIO(data)) as clean:
            self.assertEqual(clean.convert('RGBA').getpixel((0, 0))[3], 0)
        response = self.upload(make_image('WEBP'), name='image.webp', content_type='image/webp')
        self.assertEqual(response.status_code, 201, response.data)

    def test_invalid_type_animation_and_safe_decoding_limits(self):
        self.login_as(self.owner)
        for raw, label in [
            (b'not an image', 'corrupted'),
            (make_image('GIF'), 'GIF masquerading as PNG'),
            (b'<svg xmlns="http://www.w3.org/2000/svg"></svg>', 'SVG'),
            (b'', 'empty'),
        ]:
            with self.subTest(label=label):
                response = self.upload(raw)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn('error', response.data)
        animated = BytesIO()
        with Image.new('RGB', (16, 16), 'red') as frame, Image.new('RGB', (16, 16), 'blue') as next_frame:
            frame.save(animated, format='PNG', save_all=True, append_images=[next_frame], duration=100, loop=0)
        response = self.upload(animated.getvalue())
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('Animated', response.data['error'])
        response = self.upload(make_image(size=(5001, 5001), mode='1', color=0))
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('safe decoding limit', response.data['error'])
        self.assertFalse(PostImage.objects.exists())

    def test_exact_input_size_cap_and_multipart_only(self):
        self.login_as(self.owner)
        raw = make_image('JPEG')
        boundary = raw + b'\x00' * (MAX_IMAGE_BYTES - len(raw))
        response = self.upload(boundary, name='boundary.jpg', content_type='image/jpeg')
        self.assertEqual(response.status_code, 201, response.data)
        response = self.upload(boundary + b'\x00', name='large.jpg', content_type='image/jpeg')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('5 MiB', response.data['error'])
        self.assertEqual(self.client.post(self.upload_url, {}, format='multipart').status_code, 400)
        self.assertEqual(self.client.post(self.upload_url, {'image': [
            SimpleUploadedFile('one.png', make_image(), content_type='image/png'),
            SimpleUploadedFile('two.png', make_image(), content_type='image/png'),
        ]}, format='multipart').status_code, 400)
        self.assertEqual(self.client.post(self.upload_url, {'image': 'abc'}, format='json').status_code, 415)

    def test_draft_privacy_publish_immutable_and_delete_last_reference(self):
        self.login_as(self.owner)
        uploaded = self.upload().data
        url = uploaded['url']
        content = self.image_reference(url)
        draft = self.client.post('/api/posts/drafts/', {'title': 'Private draft', 'content': content}, format='json')
        self.assertEqual(draft.status_code, 201, draft.data)
        draft_url = f'/api/posts/drafts/{draft.data["id"]}/'
        self.assert_private(url)
        published = self.client.post(draft_url + 'publish/', {}, format='json')
        self.assertEqual(published.status_code, 201, published.data)
        self.assertEqual(published.data['content'], content)
        self.assertFalse(Draft.objects.filter(pk=draft.data['id']).exists())
        image = PostImage.objects.get(pk=uploaded['id'])
        self.assertEqual(list(image.posts.values_list('pk', flat=True)), [published.data['id']])
        self.assert_public(url)
        detail = f'/api/posts/{published.data["id"]}/'
        self.login_as(self.owner)
        self.assertEqual(self.client.patch(detail, {'title': 'Edited'}, format='json').status_code, 405)
        self.assertEqual(self.client.patch(detail, {'content': 'Text only'}, format='json').status_code, 405)
        self.assert_public(url)
        self.login_as(self.owner)
        second = self.create_post(content, title='Second article')
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assert_public(url)
        self.login_as(self.owner)
        self.assertEqual(self.client.delete(f'/api/posts/{second.data["id"]}/').status_code, 204)
        self.assert_private(url)

    def test_multiple_owned_posts_and_foreign_public_links_do_not_transfer_association(self):
        self.login_as(self.owner)
        uploaded = self.upload().data
        url = uploaded['url']
        content = self.image_reference(url)
        first = self.create_post(content)
        second = self.create_post(content, title='Second')
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.login_as(self.reader)
        third = self.create_post(content, title='Foreign public embed')
        self.assertEqual(third.status_code, 201, third.data)
        image = PostImage.objects.get(pk=uploaded['id'])
        self.assertEqual(set(image.posts.values_list('pk', flat=True)), {first.data['id'], second.data['id']})
        self.assertEqual(image.owner_id, 91)
        self.login_as(self.owner)
        self.assertEqual(self.client.delete(f'/api/posts/{first.data["id"]}/').status_code, 204)
        self.assert_public(url)
        self.login_as(self.owner)
        self.assertEqual(self.client.delete(f'/api/posts/{second.data["id"]}/').status_code, 204)
        self.assert_private(url)
        self.assertTrue(Post.objects.filter(pk=third.data['id'], author_id=92).exists())

    def test_foreign_private_and_unknown_embeds_rejected_atomically(self):
        self.login_as(self.owner)
        uploaded = self.upload().data
        url = uploaded['url']
        content = self.image_reference(url)
        self.login_as(self.reader)
        reference = self.create_post(content, title='Cannot publish')
        self.assertEqual(reference.status_code, 400, reference.data)
        self.assertFalse(Post.objects.filter(title='Cannot publish').exists())
        unknown = self.create_post(self.image_reference(f'/api/posts/images/{uuid4()}/'))
        self.assertEqual(unknown.status_code, 400, unknown.data)
        malformed = self.create_post(self.image_reference('/api/posts/images/bad-id/'))
        self.assertEqual(malformed.status_code, 400, malformed.data)
        draft = self.client.post('/api/posts/drafts/', {'title': 'Foreign private draft', 'content': content}, format='json')
        self.assertEqual(draft.status_code, 201, draft.data)
        result = self.client.post(f'/api/posts/drafts/{draft.data["id"]}/publish/', {}, format='json')
        self.assertEqual(result.status_code, 400, result.data)
        self.assertTrue(Draft.objects.filter(pk=draft.data['id']).exists())
        original = self.create_post('Original content', title='Unchanged')
        self.assertEqual(original.status_code, 201, original.data)
        changed = self.client.patch(f'/api/posts/{original.data["id"]}/', {
            'title': 'Not saved', 'content': content, 'tags': ['failed-tag'],
        }, format='json')
        self.assertEqual(changed.status_code, 405, changed.data)
        unchanged = Post.objects.get(pk=original.data['id'])
        self.assertEqual(unchanged.title, 'Unchanged')
        self.assertEqual(unchanged.content, 'Original content')
        self.assertFalse(unchanged.tags.exists())
        self.assert_private(url)

    def test_code_escaped_and_plain_references_do_not_publish_images(self):
        self.login_as(self.owner)
        uploaded = self.upload().data
        url = uploaded['url']
        content = self.image_reference(url)
        text = f'''Raw URL: {url}

`{content}`

```md
{content}
```

    {content}

\\{content}

<!-- {content} -->
'''
        self.assertEqual(self.create_post(text).status_code, 201)
        self.assert_private(url)
        self.assertEqual(self.create_post(f'![Illustration][asset]\n\n[asset]: {url}').status_code, 201)
        self.assert_public(url)

    def test_image_upload_throttle_is_per_account(self):
        self.login_as(self.owner)
        for _ in range(10):
            result = self.upload()
            self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.upload().status_code, 429)
        self.login_as(self.reader)
        self.assertEqual(self.upload().status_code, 201)
