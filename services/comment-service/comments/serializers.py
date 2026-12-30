from rest_framework import serializers
from .models import Comment


class CommentSerializer(serializers.ModelSerializer):
    post_id = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    content = serializers.CharField(max_length=5000, allow_blank=False)

    class Meta:
        model = Comment
        fields = [
            'id',
            'post_id',
            'author_id',
            'author_username',
            'content',
            'created_at'
        ]
        read_only_fields = ['id', 'author_id', 'author_username', 'created_at']
