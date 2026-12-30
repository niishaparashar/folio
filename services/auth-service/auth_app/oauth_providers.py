"""Server-side OAuth/OIDC provider exchanges; never expose provider access tokens."""
import base64
import hashlib
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import jwt
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


PROVIDERS = {
    'google': ('https://accounts.google.com/o/oauth2/v2/auth', 'https://oauth2.googleapis.com/token', 'openid email'),
    'github': ('https://github.com/login/oauth/authorize', 'https://github.com/login/oauth/access_token', 'read:user user:email'),
}
GOOGLE_KEYS = jwt.PyJWKClient('https://www.googleapis.com/oauth2/v3/certs', timeout=6)


class ProviderError(Exception):
    # Only these fixed categories can be surfaced or logged. Never include
    # raw error descriptions, tokens, provider response bodies, or emails.
    categories = frozenset({
        'provider_unavailable', 'provider_configuration', 'provider_code',
        'provider_response', 'identity_keys', 'identity_claims', 'email_unverified',
    })

    def __init__(self, category='provider_response'):
        self.category = category if category in self.categories else 'provider_response'
        super().__init__(self.category)


def provider_error(payload):
    code = payload.get('error') if isinstance(payload, dict) else None
    if code in ('invalid_client', 'unauthorized_client', 'incorrect_client_credentials', 'redirect_uri_mismatch'):
        return ProviderError('provider_configuration')
    if code in ('invalid_grant', 'bad_verification_code', 'incorrect_code_verifier'):
        return ProviderError('provider_code')
    return ProviderError('provider_response')


def origin():
    value = os.getenv('FOLIO_OAUTH_ORIGIN', '').strip().rstrip('/')
    try:
        url = urlsplit(value)
        if url.scheme not in ('https', 'http') or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
            return ''
        # Never allow a plaintext non-loopback deployment.
        if url.scheme == 'http' and (
            settings.SESSION_COOKIE_SECURE or url.hostname not in ('localhost', '127.0.0.1', '::1')
        ):
            return ''
        if url.port is not None and not (1 <= url.port <= 65535):
            return ''
        return value
    except ValueError:
        return ''


def credentials(provider):
    if provider not in PROVIDERS or not origin():
        return None
    prefix = provider.upper() + '_OAUTH_CLIENT_'
    client_id, client_secret = os.getenv(prefix + 'ID', '').strip(), os.getenv(prefix + 'SECRET', '').strip()
    return (client_id, client_secret) if client_id and client_secret else None


def callback_uri(provider):
    return origin() + '/api/auth/oauth/' + provider + '/callback/'


def authorization_url(provider, state, verifier, nonce):
    client_id, _ = credentials(provider)
    authorize, _, scope = PROVIDERS[provider]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).decode('ascii').rstrip('=')
    params = {
        'client_id': client_id, 'redirect_uri': callback_uri(provider),
        'response_type': 'code', 'scope': scope, 'state': state,
        'code_challenge': challenge, 'code_challenge_method': 'S256',
    }
    params['prompt'] = 'select_account'
    if provider == 'google':
        params['nonce'] = nonce
    return authorize + '?' + urlencode(params)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Don't forward sensitive token requests or bearer headers to redirects.
        return None


def request_json(url, data=None, bearer=None):
    headers = {'Accept': 'application/json', 'User-Agent': 'Folio-OAuth/1.0'}
    if data is not None:
        data = urlencode(data).encode('ascii')
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    if bearer:
        headers['Authorization'] = 'Bearer ' + bearer
        headers['Accept'] = 'application/vnd.github+json'
        headers['X-GitHub-Api-Version'] = '2022-11-28'
    try:
        with build_opener(_NoRedirect()).open(Request(url, data=data, headers=headers), timeout=6) as response:
            payload = response.read(262145)
        if len(payload) > 262144:
            raise ProviderError()
        return json.loads(payload)
    except HTTPError as exc:
        # OAuth token endpoints can signal invalid client/code in a small
        # JSON HTTP 4xx response; classify only a fixed known error code.
        try:
            payload = json.loads(exc.read(8192))
        except (OSError, ValueError, TypeError):
            payload = None
        raise provider_error(payload) from None
    except (URLError, OSError) as exc:
        raise ProviderError('provider_unavailable') from exc
    except (ValueError, TypeError) as exc:
        raise ProviderError('provider_response') from exc


def verified_identity(subject, email):
    if not isinstance(subject, str) or not subject or len(subject) > 255:
        raise ProviderError()
    if not isinstance(email, str) or len(email) > 254:
        raise ProviderError()
    try:
        validate_email(email)
    except ValidationError as exc:
        raise ProviderError() from exc
    return subject, email.lower()


def google_identity(token, client_id, nonce):
    try:
        if not isinstance(token, str) or len(token) > 16384:
            raise ProviderError()
        try:
            key = GOOGLE_KEYS.get_signing_key_from_jwt(token)
        except jwt.PyJWKClientError as exc:
            raise ProviderError('identity_keys') from exc
        claims = jwt.decode(
            token, key.key, algorithms=['RS256'], audience=client_id,
            issuer=['https://accounts.google.com', 'accounts.google.com'],
            options={'require': ['exp', 'iat', 'iss', 'sub', 'aud', 'nonce', 'email']},
            leeway=10,
        )
        # Multiple audiences must identify this client as the authorized party.
        if (claims.get('azp') is not None or isinstance(claims['aud'], list)) and claims.get('azp') != client_id:
            raise ProviderError()
        if claims.get('nonce') != nonce:
            raise ProviderError('identity_claims')
        # Google documents both JSON true and the string "true" in signed
        # ID-token payloads. Accept exactly those, never truthy values.
        verified = claims.get('email_verified')
        if verified is not True and not (isinstance(verified, str) and verified == 'true'):
            raise ProviderError('email_unverified')
        return verified_identity(claims['sub'], claims['email'])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, OSError) as exc:
        raise ProviderError('identity_claims') from exc


def exchange_identity(provider, code, verifier, nonce):
    config = credentials(provider)
    if not config:
        raise ProviderError('provider_configuration')
    client_id, client_secret = config
    _, token_url, _ = PROVIDERS[provider]
    params = {
        'client_id': client_id, 'client_secret': client_secret, 'code': code,
        'redirect_uri': callback_uri(provider), 'code_verifier': verifier,
    }
    if provider == 'google':
        params['grant_type'] = 'authorization_code'
    token = request_json(token_url, params)
    if not isinstance(token, dict) or token.get('error'):
        raise provider_error(token)
    if provider == 'google':
        return google_identity(token.get('id_token'), client_id, nonce)
    access = token.get('access_token')
    if not isinstance(access, str) or not access or len(access) > 4096:
        raise ProviderError()
    profile = request_json('https://api.github.com/user', bearer=access)
    emails = request_json('https://api.github.com/user/emails?per_page=100', bearer=access)
    if not isinstance(profile, dict) or type(profile.get('id')) is not int or profile['id'] <= 0 or not isinstance(emails, list):
        raise ProviderError()
    verified = [record.get('email') for record in emails if isinstance(record, dict) and record.get('verified') is True and record.get('primary') is True]
    if len(verified) != 1:
        raise ProviderError('email_unverified')
    return verified_identity(str(profile['id']), verified[0])
