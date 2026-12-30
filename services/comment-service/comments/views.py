import logging
import os

import requests
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response

from .models import Comment
from .serializers import CommentSerializer


logger = logging.getLogger(__name__)


def _post_author(post_id):
    """Return the authoritative published post owner, or a suitable API error.

    Never trust post_author_id from the client, or treat downstream failure
    as confirmation that a post exists.
    """
    base = os.getenv('POST_SERVICE_URL', 'http://post-service:8002').rstrip('/')
    try:
        response = requests.get(f'{base}/api/posts/{post_id}/', timeout=(2, 3), allow_redirects=False)
        if response.status_code == 404:
            return None, Response({'detail': 'Post not found.'}, status=status.HTTP_404_NOT_FOUND)
        if response.status_code != 200:
            raise ValueError('Post service did not return a successful response.')
        data = response.json()
        if (
            not isinstance(data, dict) or type(data.get('id')) is not int
            or data['id'] != post_id or type(data.get('author_id')) is not int
            or not 0 < data['author_id'] <= 2**31 - 1
        ):
            raise ValueError('Invalid post service response.')
        return data['author_id'], None
    except (requests.RequestException, ValueError):
        logger.warning('Post lookup failed for comment operation on post %s', post_id)
        return None, Response({'detail': 'Posts are temporarily unavailable. Please try again.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _notify_author(comment, recipient_id):
    if recipient_id == comment.author_id:
        return
    key = os.getenv('INTERNAL_SERVICE_KEY', '')
    if not key:
        logger.warning('Comment notification not sent: INTERNAL_SERVICE_KEY is not configured.')
        return
    base = os.getenv('AUTH_SERVICE_URL', 'http://auth-service:8001').rstrip('/')
    try:
        response = requests.post(
            f'{base}/api/auth/notifications/internal/',
            json={
                'recipient_id': recipient_id,
                'actor_id': comment.author_id,
                'post_id': comment.post_id,
                'comment_id': comment.pk,
                'notification_type': 'comment',
            },
            headers={'X-Internal-Service-Key': key},
            timeout=(2, 3),
            allow_redirects=False,
        )
        if not 200 <= response.status_code < 300:
            logger.warning('Comment notification delivery failed for comment %s: HTTP %s', comment.pk, response.status_code)
    except requests.RequestException:
        # The comment persists even if the notification service is down.
        logger.warning('Comment notification delivery failed for comment %s', comment.pk)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def add_comment(request):
    serializer = CommentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    recipient_id, error = _post_author(serializer.validated_data['post_id'])
    if error is not None:
        return error

    comment = serializer.save(author_id=int(request.user.id), author_username=request.user.username)
    _notify_author(comment, recipient_id)
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([AllowAny])
def get_comments(request, post_id):
    # Hide orphan comments after a post is deleted (or unpublished).
    _, error = _post_author(post_id)
    if error is not None:
        return error
    comments = Comment.objects.filter(post_id=post_id)
    return Response(CommentSerializer(comments, many=True).data)
