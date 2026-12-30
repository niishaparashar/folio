from django.db import transaction
from rest_framework import serializers
from .models import Draft, Post, Tag
from .image_assets import sync_post_images
from .previews import article_preview


MAX_CONTENT_LENGTH = 100_000
MAX_TAGS = 8


def normalize_tag(value):
    return ' '.join(value.split()).casefold()


def validate_tags(tags):
    normalized = []
    for value in tags:
        tag = normalize_tag(value)
        if not tag or len(tag) > 32:
            raise serializers.ValidationError('Tags must be between 1 and 32 characters.')
        if tag not in normalized:
            normalized.append(tag)
    return normalized


class StrictCharField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError('Expected text.')
        return super().to_internal_value(data)


class TagsField(serializers.ListField):

    def __init__(self, **kwargs):
        super().__init__(child=StrictCharField(max_length=32, allow_blank=False),
                         max_length=MAX_TAGS, **kwargs)

    def to_internal_value(self, data):
        if isinstance(data, list) and len(data) > MAX_TAGS:
            raise serializers.ValidationError(f'At most {MAX_TAGS} tags are allowed.')
        return validate_tags(super().to_internal_value(data))

    def to_representation(self, value):
        if hasattr(value, 'all'):
            return [tag.name for tag in value.all()]
        return super().to_representation(value)


class PostSerializer(serializers.ModelSerializer):
    title = StrictCharField(max_length=255, allow_blank=False)
    content = StrictCharField(max_length=MAX_CONTENT_LENGTH, allow_blank=False,
                                    trim_whitespace=False)
    tags = TagsField(required=False)
    likes_count = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            'id', 'author_id', 'author_username', 'title', 'content', 'tags',
            'likes_count', 'is_liked', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'author_id', 'author_username', 'likes_count', 'is_liked',
            'created_at', 'updated_at',
        ]

    def validate_content(self, value):
        if not value.strip():
            raise serializers.ValidationError('Content must not be blank.')
        return value

    @staticmethod
    def _set_tags(post, names):
        tag_objects = [Tag.objects.get_or_create(name=name)[0] for name in sorted(names)]
        post.tags.set(tag_objects)

    @transaction.atomic
    def create(self, validated_data):
        tags = validated_data.pop('tags', [])
        post = super().create(validated_data)
        self._set_tags(post, tags)
        sync_post_images(post)
        return post

    def update(self, instance, validated_data):
        raise serializers.ValidationError('Published posts cannot be edited.')

    def get_likes_count(self, obj):
        if hasattr(obj, 'likes_count'):
            return obj.likes_count
        return obj.likes.count()

    def get_is_liked(self, obj):
        if hasattr(obj, 'is_liked'):
            return obj.is_liked
        request = self.context.get('request')
        user_id = getattr(getattr(request, 'user', None), 'id', None)
        return bool(user_id and obj.likes.filter(user_id=user_id).exists())


class PostListSerializer(PostSerializer):
    excerpt = serializers.CharField(read_only=True)
    thumbnail_url = serializers.SerializerMethodField()

    def get_thumbnail_url(self, obj):
        # Only show an uploaded image actually associated with this public post.
        if obj.has_preview_image:
            return f'/api/posts/images/{obj.preview_image_id}/'
        return None

    class Meta(PostSerializer.Meta):
        fields = [
            'id', 'author_id', 'author_username', 'title', 'excerpt', 'thumbnail_url', 'tags',
            'likes_count', 'is_liked', 'created_at', 'updated_at',
        ]


class DraftSerializer(serializers.ModelSerializer):
    title = StrictCharField(max_length=255, allow_blank=True, required=False)
    content = StrictCharField(max_length=MAX_CONTENT_LENGTH, allow_blank=True,
                                    required=False, trim_whitespace=False)
    tags = TagsField(required=False)

    class Meta:
        model = Draft
        fields = ['id', 'title', 'content', 'tags', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class DraftListSerializer(DraftSerializer):
    excerpt = serializers.SerializerMethodField()

    class Meta(DraftSerializer.Meta):
        fields = DraftSerializer.Meta.fields + ['excerpt']

    def get_excerpt(self, obj):
        return article_preview(obj.content, limit=150)[0]
