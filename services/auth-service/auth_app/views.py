import hmac
import os
from django.conf import settings
from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from .serializers import RegisterSerializer, UserSerializer, LoginSerializer, InternalCommentNotificationSerializer
from .session_views import LoginThrottle, RegisterThrottle
from .models import User, Follow, Notification
from .avatar_views import avatar_url_for
from .email_otp_views import register_verified


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([RegisterThrottle])
def register(request):
    if settings.FOLIO_REQUIRE_EMAIL_VERIFICATION:
        return register_verified(request)
    serializer = RegisterSerializer(data=request.data)
    if serializer.is_valid():
        user = serializer.save()
        return Response(
            {
                'message': 'User registered successfully',
                'user': UserSerializer(user).data
            },
            status=status.HTTP_201_CREATED
        )
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login(request):
    # Serialize password authentication and token issuance with password resets.
    # The serializer locks a matching account before checking its password.
    with transaction.atomic():
        serializer = LoginSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.validated_data['user']
            refresh = RefreshToken.for_user(user)
            refresh['username'] = user.username
            return Response(
                {
                    'message': 'Login successful',
                    'user': UserSerializer(user).data,
                    'tokens': {
                        'access': str(refresh.access_token),
                        'refresh': str(refresh),
                    }
                },
                status=status.HTTP_200_OK
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def profile(request):
    user = request.user
    if request.method == 'GET':
        serializer = UserSerializer(user)
        return Response(serializer.data, status=status.HTTP_200_OK)
    if request.method == 'PUT':
        serializer = UserSerializer(user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([AllowAny])
def public_profile(request, username):
    try:
        user = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response(
            {'error': 'User not found'},
            status=status.HTTP_404_NOT_FOUND
        )
    return Response(
        {
            'id': user.id,
            'username': user.username,
            'display_name': user.display_name,
            'bio': user.bio,
            'created_at': user.created_at,
            'avatar_url': avatar_url_for(user),
        },
        status=status.HTTP_200_OK
    )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def toggle_follow(request, username):
    try:
        target_user = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response(
            {'error': 'User not found'},
            status=status.HTTP_404_NOT_FOUND
        )

    if request.user.id == target_user.id:
        return Response(
            {'error': 'You cannot follow yourself'},
            status=status.HTTP_400_BAD_REQUEST
        )

    with transaction.atomic():
        # Serialize overlapping toggles for this follower.
        User.objects.select_for_update().get(pk=request.user.id)
        follow, created = Follow.objects.get_or_create(
            follower_id=request.user.id,
            following_id=target_user.id,
            defaults={
                'follower_username': request.user.username,
                'following_username': target_user.username,
            }
        )

        if not created:
            follow.delete()
            following = False
        else:
            following = True
            Notification.objects.create(
                recipient_id=target_user.id,
                actor_id=request.user.id,
                actor_username=request.user.username,
                notification_type='follow',
                message=f'@{request.user.username} followed you',
            )
    return Response(
        {
            'following': following,
            'followers_count': Follow.objects.filter(following_id=target_user.id).count(),
        },
        status=status.HTTP_200_OK
    )
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_notifications_read(request):
    Notification.objects.filter(
        recipient_id=request.user.id,
        is_read=False
    ).update(is_read=True)
    return Response({'status': 'ok'})


@api_view(['GET'])
@permission_classes([AllowAny])
def follow_status(request, username):
    try:
        target_user = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response(
            {'error': 'User not found'},
            status=status.HTTP_404_NOT_FOUND
        )

    followers_count = Follow.objects.filter(following_id=target_user.id).count()
    following_count = Follow.objects.filter(follower_id=target_user.id).count()

    is_following = False
    if request.user.is_authenticated:
        is_following = Follow.objects.filter(
            follower_id=request.user.id,
            following_id=target_user.id
        ).exists()

    return Response(
        {
            'followers_count': followers_count,
            'following_count': following_count,
            'is_following': is_following,
        },
        status=status.HTTP_200_OK
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def notifications(request):
    items = Notification.objects.filter(recipient_id=request.user.id)[:20]
    unread_count = Notification.objects.filter(
        recipient_id=request.user.id,
        is_read=False
    ).count()
    return Response(
        {
            'unread_count': unread_count,
            'notifications': [
                {
                    'id': item.id,
                    'type': item.notification_type,
                    'message': item.message,
                    'actor_username': item.actor_username,
                    'is_read': item.is_read,
                    'created_at': item.created_at,
                    'source': 'auth',
                    'post_id': item.post_id,
                }
                for item in items
            ]
        },
        status=status.HTTP_200_OK
    )

@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def internal_comment_notification(request):
    # This route is service-to-service, not a user-facing notification API.
    expected = os.environ.get('INTERNAL_SERVICE_KEY', '')
    supplied = request.headers.get('X-Internal-Service-Key', '')
    if not expected or not hmac.compare_digest(expected.encode(), supplied.encode()):
        return Response({'detail': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)

    serializer = InternalCommentNotificationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    if data['recipient_id'] == data['actor_id']:
        return Response({'status': 'skipped'})

    actor = User.objects.filter(pk=data['actor_id'], is_active=True).first()
    if not actor or not User.objects.filter(pk=data['recipient_id'], is_active=True).exists():
        return Response({'detail': 'Unknown actor or recipient.'}, status=status.HTTP_404_NOT_FOUND)

    notification, created = Notification.objects.get_or_create(
        source_comment_id=data['comment_id'],
        defaults={
            'recipient_id': data['recipient_id'],
            'actor_id': actor.id,
            'actor_username': actor.username,
            'notification_type': 'comment',
            'message': f'@{actor.username} commented on your post',
            'post_id': data['post_id'],
        },
    )
    if (notification.recipient_id, notification.actor_id, notification.post_id) != (data['recipient_id'], actor.id, data['post_id']):
        return Response({'detail': 'Conflicting comment event.'}, status=status.HTTP_409_CONFLICT)
    return Response({'status': 'ok'}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
