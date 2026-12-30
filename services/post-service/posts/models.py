import uuid

from django.db import models
from .previews import article_preview


class Tag(models.Model):
    name = models.CharField(max_length=32, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Post(models.Model):
    author_id = models.IntegerField()
    author_username = models.CharField(max_length=50)
    title = models.CharField(max_length=255)
    content = models.TextField()
    excerpt = models.CharField(max_length=181, blank=True, default='')
    preview_image_id = models.UUIDField(null=True, blank=True, editable=False)
    tags = models.ManyToManyField(Tag, related_name='posts', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['-created_at', '-id'], name='post_feed_order_idx'),
            models.Index(fields=['author_username', '-created_at', '-id'], name='post_author_feed_idx'),
        ]

    def save(self, *args, **kwargs):
        # Published content is immutable; derive the preview when first saved.
        if self._state.adding:
            self.excerpt, self.preview_image_id = article_preview(self.content)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class PostImage(models.Model):
    # Images are private to their uploader until referenced by one of their
    # published posts. Deleting/editing a post removes only the association.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_id = models.IntegerField(db_index=True)
    data = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)
    posts = models.ManyToManyField(Post, related_name='images', blank=True)


class Draft(models.Model):
    author_id = models.IntegerField()
    title = models.CharField(max_length=255, blank=True, default='')
    content = models.TextField(blank=True, default='')
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        indexes = [
            models.Index(fields=['author_id', '-updated_at'], name='draft_owner_updated_idx'),
        ]

    def __str__(self):
        return self.title or 'Untitled draft'


class Like(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='likes')
    user_id = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['post', 'user_id']

    def __str__(self):
        return f'Like by user {self.user_id} on post {self.post_id}'


class Notification(models.Model):
    recipient_id = models.IntegerField()
    actor_id = models.IntegerField()
    actor_username = models.CharField(max_length=50)
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=20)
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['recipient_id', '-created_at', '-id'], name='post_notice_feed_idx'),
            models.Index(fields=['recipient_id', 'is_read'], name='post_notice_unread_idx'),
        ]

    def __str__(self):
        return self.message
