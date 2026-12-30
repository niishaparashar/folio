from collections.abc import Mapping
from django.db import transaction
from django.db.models import BooleanField, Case, Count, Exists, IntegerField, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, Concat, Length, Substr
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated, AllowAny, IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from .models import Draft, Post, Like, Notification
from .serializers import DraftSerializer, PostSerializer, PostListSerializer, normalize_tag


class FeedPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


def annotated_posts(request):
    counts = Like.objects.filter(post_id=OuterRef('pk')).order_by().values('post_id')
    counts = counts.annotate(total=Count('id')).values('total')
    user_id = getattr(request.user, 'id', None)
    liked = (Exists(Like.objects.filter(post_id=OuterRef('pk'), user_id=user_id))
             if user_id else Value(False, output_field=BooleanField()))
    return Post.objects.annotate(
        likes_count=Coalesce(Subquery(counts, output_field=IntegerField()), 0),
        is_liked=liked,
    ).prefetch_related('tags')


@api_view(['GET'])
@permission_classes([AllowAny])
def get_posts(request):
    posts = annotated_posts(request)
    author_username = request.query_params.get('author', '').strip()
    search = request.query_params.get('search', '').strip()
    tag = normalize_tag(request.query_params.get('tag', ''))
    if len(author_username) > 50 or len(search) > 100 or len(tag) > 32:
        return Response({'error': 'Filter is too long.'}, status=status.HTTP_400_BAD_REQUEST)
    if author_username:
        posts = posts.filter(author_username=author_username)
    if tag:
        posts = posts.filter(tags__name=tag)
    if search:
        tag_match = Post.tags.through.objects.filter(
            post_id=OuterRef('pk'), tag__name__icontains=search,
        )
        posts = posts.annotate(matches_tag=Exists(tag_match)).filter(
            Q(title__icontains=search) | Q(content__icontains=search) | Q(matches_tag=True)
        )
    # Return only a bounded excerpt; the full article is never loaded into Python for the feed.
    posts = posts.alias(content_length=Length('content')).annotate(
        excerpt=Case(
            When(content_length__gt=180, then=Concat(Substr('content', 1, 180), Value('…'))),
            default=Substr('content', 1, 180),
        )
    ).defer('content').order_by('-created_at', '-id')
    paginator = FeedPagination()
    page = paginator.paginate_queryset(posts, request)
    return paginator.get_paginated_response(PostListSerializer(page, many=True, context={'request': request}).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def create_post(request):
    serializer = PostSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    serializer.save(author_id=int(request.user.id), author_username=request.user.username)
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticatedOrReadOnly])
def post_detail(request, pk):
    if request.method == 'GET':
        post = get_object_or_404(annotated_posts(request), pk=pk)
        return Response(PostSerializer(post, context={'request': request}).data)

    with transaction.atomic():
        post = get_object_or_404(Post.objects.select_for_update(), pk=pk)
        if post.author_id != int(request.user.id):
            return Response({'error': 'You can only modify your own posts.'},
                            status=status.HTTP_403_FORBIDDEN)
        if request.method == 'DELETE':
            post.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        serializer = PostSerializer(post, data=request.data, partial=request.method == 'PATCH',
                                    context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def drafts(request):
    owned = Draft.objects.filter(author_id=int(request.user.id))
    if request.method == 'GET':
        # A bounded list of the most recently edited drafts; users can delete old drafts.
        return Response(DraftSerializer(owned[:50], many=True).data)
    if owned.count() >= 50:
        return Response({'error': 'Draft limit reached. Publish or delete an existing draft.'},
                        status=status.HTTP_409_CONFLICT)
    serializer = DraftSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save(author_id=int(request.user.id))
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def draft_detail(request, pk):
    with transaction.atomic():
        draft = get_object_or_404(Draft.objects.select_for_update(), pk=pk,
                                  author_id=int(request.user.id))
        if request.method == 'DELETE':
            draft.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        if request.method == 'PATCH':
            serializer = DraftSerializer(draft, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
        return Response(DraftSerializer(draft).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def publish_draft(request, pk):
    if not isinstance(request.data, Mapping):
        return Response({'error': 'Expected a JSON object.'}, status=status.HTTP_400_BAD_REQUEST)
    with transaction.atomic():
        draft = get_object_or_404(Draft.objects.select_for_update(), pk=pk,
                                  author_id=int(request.user.id))
        data = {'title': draft.title, 'content': draft.content, 'tags': draft.tags}
        for field in data:
            if field in request.data:
                data[field] = request.data[field]
        serializer = PostSerializer(data=data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save(author_id=int(request.user.id), author_username=request.user.username)
        draft.delete()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def toggle_like(request, pk):
    if not isinstance(request.data, Mapping):
        return Response({'error': 'Expected a JSON object.'}, status=status.HTTP_400_BAD_REQUEST)
    desired = request.data.get('liked') if 'liked' in request.data else None
    if 'liked' in request.data and not isinstance(desired, bool):
        return Response({'error': 'liked must be a boolean.'}, status=status.HTTP_400_BAD_REQUEST)

    user_id = int(request.user.id)
    with transaction.atomic():
        # Lock the post while changing likes to serialize concurrent toggles and notification creation.
        post = get_object_or_404(Post.objects.select_for_update(), pk=pk)
        existing = Like.objects.filter(post=post, user_id=user_id)
        liked = desired if desired is not None else not existing.exists()
        if liked:
            _, created = Like.objects.get_or_create(post=post, user_id=user_id)
            if created and post.author_id != user_id:
                message = f'@{request.user.username} liked your post "{post.title}"'
                Notification.objects.create(
                    recipient_id=post.author_id,
                    actor_id=user_id,
                    actor_username=request.user.username,
                    post=post,
                    notification_type='like',
                    message=message[:255],
                )
        else:
            existing.delete()
        return Response({'liked': liked, 'likes_count': post.likes.count()})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def notifications(request):
    owned = Notification.objects.filter(recipient_id=int(request.user.id))
    return Response({
        'unread_count': owned.filter(is_read=False).count(),
        'notifications': [
            {
                'id': item.id,
                'type': item.notification_type,
                'message': item.message,
                'actor_username': item.actor_username,
                'post_id': item.post_id,
                'is_read': item.is_read,
                'created_at': item.created_at,
                'source': 'post',
            }
            for item in owned[:20]
        ],
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_notifications_read(request):
    updated = Notification.objects.filter(recipient_id=int(request.user.id), is_read=False).update(is_read=True)
    return Response({'updated': updated, 'unread_count': 0})
