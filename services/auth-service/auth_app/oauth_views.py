"""OAuth authorization-code entry, callback and browser-bound completion."""
import hashlib
import logging
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpResponseRedirect
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes, authentication_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.exceptions import Throttled
from rest_framework_simplejwt.tokens import RefreshToken

from .models import OAuthAttempt, OAuthIdentity, User
from .oauth_providers import PROVIDERS, ProviderError, authorization_url, credentials, exchange_identity, origin
from .serializers import UserSerializer
from .session_views import LoginThrottle, _RemoteAddressThrottle

logger = logging.getLogger(__name__)
COOKIE = 'folio_oauth_attempt'
COOKIE_PATH = '/api/auth/oauth/'
USERNAME = re.compile(r'[A-Za-z0-9_.-]{1,50}\Z')
START_LIFETIME = 600
COMPLETE_LIFETIME = 300


class OAuthStartThrottle(_RemoteAddressThrottle):
    scope = 'oauth_start'
    rate = '10/minute'


class OAuthCompleteThrottle(_RemoteAddressThrottle):
    scope = 'oauth_complete'
    rate = '20/minute'


class OAuthCallbackThrottle(_RemoteAddressThrottle):
    scope = 'oauth_callback'
    rate = '30/minute'


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def browser_digest(request):
    raw = request.COOKIES.get(COOKIE, '')
    return digest(raw) if re.fullmatch(r'[A-Za-z0-9_-]{43}', raw) else ''


def headers(response):
    response['Cache-Control'] = 'no-store'
    response['Referrer-Policy'] = 'no-referrer'
    return response


def clear_cookie(response):
    response.delete_cookie(COOKIE, path=COOKIE_PATH, samesite='Lax')
    return headers(response)


def same_origin(request):
    return bool(origin() and request.headers.get('Origin') == origin())


def error(message, status=400, clear=False):
    response = Response({'detail': message, **({'restart_required': True} if clear else {})}, status=status)
    return clear_cookie(response) if clear else headers(response)


def complete_redirect(result):
    return headers(HttpResponseRedirect('/oauth/complete?result=' + result))


def failed_redirect(provider, category):
    # Never interpolate an arbitrary path/query value or the provider body.
    name = provider if provider in PROVIDERS else 'unknown'
    known = ProviderError.categories | {'browser_state', 'provider_denied', 'attempt_expired'}
    reason = category if category in known else 'provider_response'
    logger.warning('OAuth callback failed: provider=%s category=%s', name, reason)
    return complete_redirect('failed&provider=' + name + '&reason=' + reason)


def active_user_id(request):
    return request.user.pk if request.user.is_authenticated and request.user.is_active else None


@api_view(['GET'])
@permission_classes([AllowAny])
def config(request):
    user_id = active_user_id(request)
    linked = list(OAuthIdentity.objects.filter(user_id=user_id).values_list('provider', flat=True)) if user_id else []
    return headers(Response({'providers': {name: bool(credentials(name)) for name in PROVIDERS}, 'linked': linked}))


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([OAuthStartThrottle])
def start(request, provider):
    if not credentials(provider):
        return error('This sign-in provider is not configured.', 503)
    if not same_origin(request):
        return error('OAuth must begin on the configured Folio website.', 403)
    if not isinstance(request.data, dict) or request.data.get('mode') not in ('login', 'link'):
        return error('Choose a valid authorization mode.')
    linking = request.data['mode'] == 'link'
    user_id = active_user_id(request)
    if linking and not user_id:
        return error('Sign in to your existing account first.', 401)
    if not linking and user_id:
        return error('Sign out before signing in with a different account.')
    state, browser, verifier, nonce = [secrets.token_urlsafe(32) for _ in range(4)]
    with transaction.atomic():
        OAuthAttempt.objects.filter(expires_at__lte=timezone.now()).delete()
        old = browser_digest(request)
        if old:
            OAuthAttempt.objects.filter(browser_digest=old).delete()
        OAuthAttempt.objects.create(
            browser_digest=digest(browser), state_digest=digest(state), provider=provider,
            nonce=nonce, verifier=verifier, link_user_id=user_id if linking else None,
            expires_at=timezone.now() + timedelta(seconds=START_LIFETIME),
        )
    response = headers(Response({'authorization_url': authorization_url(provider, state, verifier, nonce)}))
    response.set_cookie(COOKIE, browser, max_age=START_LIFETIME, secure=settings.SESSION_COOKIE_SECURE or origin().startswith('https://'),
                        httponly=True, samesite='Lax', path=COOKIE_PATH)
    return response


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([OAuthCallbackThrottle])
def callback(request, provider):
    state = request.query_params.get('state', '')
    code = request.query_params.get('code', '')
    browser = browser_digest(request)
    if not credentials(provider):
        return failed_redirect(provider, 'provider_configuration')
    if not browser or not re.fullmatch(r'[A-Za-z0-9_-]{43}', state):
        return failed_redirect(provider, 'browser_state')
    with transaction.atomic():
        attempt = OAuthAttempt.objects.select_for_update().filter(
            browser_digest=browser, state_digest=digest(state), provider=provider,
            stage='started', expires_at__gt=timezone.now(),
        ).first()
        if not attempt:
            return failed_redirect(provider, 'browser_state')
        # Claim before any network exchange, preventing concurrent callback replay.
        attempt.stage = 'claimed'
        attempt.save(update_fields=['stage'])
    if request.query_params.get('error') or not code or len(code) > 4096:
        OAuthAttempt.objects.filter(pk=browser, stage='claimed').delete()
        return clear_cookie(failed_redirect(provider, 'provider_denied'))
    try:
        subject, email = exchange_identity(provider, code, attempt.verifier, attempt.nonce)
    except ProviderError as exc:
        OAuthAttempt.objects.filter(pk=browser, stage='claimed').delete()
        return clear_cookie(failed_redirect(provider, exc.category))
    success = OAuthAttempt.objects.filter(pk=browser, stage='claimed', expires_at__gt=timezone.now()).update(
        stage='ready', subject=subject, email=email, verifier='', nonce='',
        expires_at=timezone.now() + timedelta(seconds=COMPLETE_LIFETIME),
    )
    if not success:
        return clear_cookie(failed_redirect(provider, 'attempt_expired'))
    # Callback carries no account identifiers or Folio JWTs in the URL.
    response = complete_redirect('ready')
    response.set_cookie(COOKIE, request.COOKIES[COOKIE], max_age=COMPLETE_LIFETIME,
                        secure=settings.SESSION_COOKIE_SECURE or origin().startswith('https://'), httponly=True, samesite='Lax', path=COOKIE_PATH)
    return response


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([OAuthCompleteThrottle])
def exchange(request):
    if not same_origin(request):
        return error('OAuth must finish on the configured Folio website.', 403)
    browser = browser_digest(request)
    if not browser:
        return error('Authorization expired or was already used. Please start again.', clear=True)
    if not isinstance(request.data, dict):
        return error('Invalid completion request.')
    username = request.data.get('username', '')
    if not isinstance(username, str):
        return error('Choose a username using letters, numbers, dots, hyphens or underscores.')
    try:
        with transaction.atomic():
            attempt = OAuthAttempt.objects.select_for_update().filter(
                pk=browser, stage__in=('ready', 'existing'), expires_at__gt=timezone.now(),
            ).first()
            if not attempt or not credentials(attempt.provider):
                return error('Authorization expired or was already used. Please start again.', clear=True)
            identity = OAuthIdentity.objects.filter(provider=attempt.provider, subject=attempt.subject).select_related('user').first()
            user_id = active_user_id(request)
            if attempt.stage == 'existing':
                # OAuth verified the provider identity, but email alone is not
                # proof of ownership of an already existing Folio account.
                # Confirmation uses the same IP throttle as normal password login.
                matches = list(User.objects.select_for_update().filter(
                    email__iexact=attempt.email,
                ).order_by('pk')[:2])
                if len(matches) != 1 or matches[0].pk != attempt.link_user_id or not matches[0].is_active or not matches[0].has_usable_password():
                    attempt.delete()
                    return error('Sign in to your existing Folio account and connect this provider from your profile.', 409, clear=True)
                user = matches[0]
                if user_id and user_id != user.pk:
                    return error('Sign out of the other Folio account, then confirm this connection.', 403)
                password = request.data.get('password')
                if password is None:
                    return headers(Response({'confirm_password': True, 'provider': attempt.provider}))
                if not isinstance(password, str) or not password or len(password) > 128:
                    return error('Enter your existing Folio password.')
                throttle = LoginThrottle()
                if not throttle.allow_request(request, exchange):
                    raise Throttled(wait=throttle.wait())
                # Lock and recheck the connected identity before attempting proof.
                existing = OAuthIdentity.objects.filter(user=user, provider=attempt.provider).first()
                if (identity and identity.user_id != user.pk) or (existing and existing.subject != attempt.subject):
                    attempt.delete()
                    return error('This provider is already connected to another identity. Use your existing Folio sign-in.', 409, clear=True)
                if not user.check_password(password):
                    return error('Incorrect Folio password. Try again or reset it from the sign-in page.')
                if not identity:
                    OAuthIdentity.objects.create(user=user, provider=attempt.provider, subject=attempt.subject)
                refresh = RefreshToken.for_user(user)
                refresh['username'] = user.username
                attempt.delete()
                return clear_cookie(Response({
                    'user': UserSerializer(user).data,
                    'tokens': {'access': str(refresh.access_token), 'refresh': str(refresh)},
                }))
            if attempt.link_user_id:
                # Check both the original target account and the still-authenticated browser.
                if user_id != attempt.link_user_id:
                    return error('Sign in to the original Folio account before linking.', 403, clear=True)
                user = User.objects.select_for_update().get(pk=user_id, is_active=True)
                existing = OAuthIdentity.objects.filter(user=user, provider=attempt.provider).first()
                if (identity and identity.user_id != user.pk) or (existing and existing.subject != attempt.subject):
                    attempt.delete()
                    return error('This provider cannot be linked to this Folio account.', 409, clear=True)
                if not identity:
                    OAuthIdentity.objects.create(user=user, provider=attempt.provider, subject=attempt.subject)
                attempt.delete()
                return clear_cookie(Response({'linked': attempt.provider, 'username': user.username}))
            if user_id:
                return error('Sign out before completing a new login.', 403, clear=True)
            if identity:
                user = identity.user
                if not user.is_active:
                    attempt.delete()
                    return error('Unable to sign in with this provider.', 403, clear=True)
            else:
                # Email alone must never link OAuth to a pre-existing account.
                # Existing users can sign in normally, then link on their profile.
                matches = list(User.objects.select_for_update().filter(email__iexact=attempt.email).order_by('pk')[:2])
                if matches:
                    if len(matches) != 1 or not matches[0].is_active or not matches[0].has_usable_password():
                        attempt.delete()
                        return error('Sign in to your existing Folio account, then connect this provider from your profile.', 409, clear=True)
                    attempt.stage = 'existing'
                    attempt.link_user = matches[0]
                    attempt.save(update_fields=['stage', 'link_user'])
                    return headers(Response({'confirm_password': True, 'provider': attempt.provider}))
                if not username:
                    return headers(Response({'choose_username': True, 'provider': attempt.provider}))
                if not USERNAME.fullmatch(username) or username in ('.', '..') or User.objects.filter(username__iexact=username).exists():
                    return error('Choose an available username using letters, numbers, dots, hyphens or underscores.', 400)
                # No provider name, profile picture, or email is published automatically.
                # This account signs in through its connected provider; it has no local password.
                user = User.objects.create_user(email=attempt.email, username=username, password=None)
                OAuthIdentity.objects.create(user=user, provider=attempt.provider, subject=attempt.subject)
            refresh = RefreshToken.for_user(user)
            refresh['username'] = user.username
            attempt.delete()
            return clear_cookie(Response({
                'user': UserSerializer(user).data,
                'tokens': {'access': str(refresh.access_token), 'refresh': str(refresh)},
            }))
    except (IntegrityError, User.DoesNotExist):
        # Unique subject/user constraints and the locked attempt protect concurrent completion.
        return error('That account or username is unavailable. Please start again.', 409, clear=True)
