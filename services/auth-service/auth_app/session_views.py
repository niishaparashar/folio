from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .models import User


class _RemoteAddressThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class LoginThrottle(_RemoteAddressThrottle):
    scope = 'login'
    rate = '10/minute'


class RegisterThrottle(_RemoteAddressThrottle):
    scope = 'register'
    rate = '5/hour'


class RefreshThrottle(_RemoteAddressThrottle):
    scope = 'refresh'
    rate = '60/minute'


class LockedTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        try:
            with transaction.atomic():
                refresh = RefreshToken(attrs['refresh'])
                user_id = refresh[api_settings.USER_ID_CLAIM]
                # Also serialize rotation with a password reset revoking all refresh tokens.
                if User.objects.select_for_update().filter(pk=user_id, is_active=True).first() is None:
                    raise InvalidToken('No active account found for this token.')
                # Serialize concurrent uses of this token. outstand also covers
                # tokens issued before the blacklist app was first enabled.
                token, _ = refresh.outstand()
                OutstandingToken.objects.select_for_update().get(pk=token.pk)
                refresh.check_blacklist()
                # Standard SimpleJWT validation and rotation/blacklisting.
                return super().validate(attrs)
        except (KeyError, ValueError, TypeError, User.DoesNotExist) as exc:
            raise InvalidToken('Invalid refresh token.') from exc


class LockedTokenRefreshView(TokenRefreshView):
    serializer_class = LockedTokenRefreshSerializer
    throttle_classes = [RefreshThrottle]


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([RefreshThrottle])
def logout(request):
    serializer = LogoutSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            refresh = RefreshToken(serializer.validated_data['refresh'])
            token, _ = refresh.outstand()
            OutstandingToken.objects.select_for_update().get(pk=token.pk)
            refresh.check_blacklist()
            refresh.blacklist()
    except TokenError:
        # An expired/already-revoked credential cannot start a new session.
        # Logout is idempotent and does not reveal token state.
        pass
    return Response(status=204)
