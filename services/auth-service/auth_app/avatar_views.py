"""Avatar validation, normalization, and image-only HTTP endpoints."""

import struct
import warnings
from io import BytesIO

from django.db import transaction
from django.http import HttpResponse
from django.urls import reverse
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import status
from rest_framework.decorators import (
    api_view, authentication_classes, parser_classes, permission_classes, renderer_classes, throttle_classes,
)
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .models import Avatar, User


MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_MULTIPART_BYTES = 6 * 1024 * 1024
MAX_DECODE_PIXELS = 16_000_000
MAX_EDGE = 512
ALLOWED_FORMATS = ('JPEG', 'PNG', 'WEBP')


class AvatarValidationError(ValueError):
    pass


class AvatarImageRenderer(BaseRenderer):
    """Allow clients sending Accept: image/webp as well as generic requests."""

    media_type = 'image/webp'
    format = 'webp'
    charset = None
    render_style = 'binary'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        # Successful images use HttpResponse directly. Errors are represented
        # by their HTTP status when the client explicitly requests an image.
        return b''


class AvatarUploadThrottle(UserRateThrottle):
    scope = 'avatar_upload'
    rate = '10/minute'

    def get_cache_key(self, request, view):
        if request.method != 'POST' or not request.user.is_authenticated:
            return None
        return super().get_cache_key(request, view)


def versioned_avatar_url(user, updated_at):
    path = reverse('user_avatar', kwargs={'username': user.username})
    # A new URL forces an existing <img> to reload after replacement.
    return f"{path}?v={updated_at.strftime('%Y%m%d%H%M%S%f')}"


def avatar_url_for(user):
    """Fetch only the revision timestamp, never image bytes, for profiles."""
    if not user.is_active:
        return None
    updated_at = Avatar.objects.filter(user_id=user.pk).values_list('updated_at', flat=True).first()
    return versioned_avatar_url(user, updated_at) if updated_at is not None else None


def normalize_avatar(upload):
    """Decode only supported single-frame images and write fresh WebP pixels."""
    if not upload.size:
        raise AvatarValidationError('Choose a non-empty image file.')
    if upload.size > MAX_UPLOAD_BYTES:
        raise AvatarValidationError('Avatar images must be 5 MiB or smaller.')

    try:
        payload = upload.read(MAX_UPLOAD_BYTES + 1)
        if not payload or len(payload) > MAX_UPLOAD_BYTES:
            raise AvatarValidationError('Avatar images must be 5 MiB or smaller.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(payload), formats=ALLOWED_FORMATS) as source:
                if source.format not in ALLOWED_FORMATS:
                    raise AvatarValidationError('Use a JPEG, PNG or WebP image.')
                if source.width < 1 or source.height < 1 or source.width * source.height > MAX_DECODE_PIXELS:
                    raise AvatarValidationError('Image dimensions exceed the 16 megapixel safety limit.')
                if getattr(source, 'is_animated', False) or getattr(source, 'n_frames', 1) > 1:
                    raise AvatarValidationError('Animated images are not supported.')
                source.verify()

            # Pillow verify() invalidates the decoder. Reopen and force a full decode.
            with Image.open(BytesIO(payload), formats=ALLOWED_FORMATS) as source:
                source.load()
                # Respect photo orientation before discarding EXIF metadata.
                oriented = ImageOps.exif_transpose(source)
                mode = 'RGBA' if 'A' in oriented.getbands() or 'transparency' in oriented.info else 'RGB'
                pixels = oriented.convert(mode)
                pixels.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
                # Copy only pixels into an image with no EXIF, XMP, ICC, comments, or filename.
                clean = Image.new(mode, pixels.size)
                clean.paste(pixels)
                output = BytesIO()
                clean.save(output, format='WEBP', quality=85, method=4)
                return output.getvalue()
    except AvatarValidationError:
        raise
    except (
        Image.DecompressionBombError, Image.DecompressionBombWarning,
        UnidentifiedImageError, OSError, SyntaxError, ValueError,
        EOFError, RuntimeError, OverflowError, struct.error, IndexError, TypeError,
    ) as exc:
        raise AvatarValidationError(
            'Invalid or unsafe image. Choose a non-animated JPEG, PNG or WebP file.'
        ) from exc


@api_view(['POST', 'DELETE'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser])
@throttle_classes([AvatarUploadThrottle, UserRateThrottle])
def profile_avatar(request):
    if request.method == 'POST':
        try:
            content_length = int(request.META.get('CONTENT_LENGTH') or 0)
        except (ValueError, TypeError):
            return Response({'detail': 'Invalid upload length.'}, status=status.HTTP_400_BAD_REQUEST)
        if content_length > MAX_MULTIPART_BYTES:
            return Response({'detail': 'Avatar images must be 5 MiB or smaller.'}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        files = request.FILES.getlist('image')
        if len(files) != 1:
            return Response({'detail': 'Submit exactly one image file.'}, status=status.HTTP_400_BAD_REQUEST)
        upload = files[0]
        if upload.size > MAX_UPLOAD_BYTES:
            return Response({'detail': 'Avatar images must be 5 MiB or smaller.'}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        try:
            image = normalize_avatar(upload)
        except AvatarValidationError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    # Serialize the owner's mutations. Never trust a supplied user identifier.
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=request.user.pk, is_active=True).first()
        if user is None:
            return Response({'detail': 'No active account found.'}, status=status.HTTP_401_UNAUTHORIZED)
        if request.method == 'DELETE':
            Avatar.objects.filter(user_id=user.pk).delete()
            return Response({'avatar_url': None})
        avatar, _ = Avatar.objects.update_or_create(user_id=user.pk, defaults={'image': image})
        avatar_url = versioned_avatar_url(user, avatar.updated_at)
    return Response({'avatar_url': avatar_url})


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
@renderer_classes([JSONRenderer, AvatarImageRenderer])
def user_avatar(request, username):
    image = Avatar.objects.filter(
        user__username=username, user__is_active=True,
    ).values_list('image', flat=True).first()
    if image is None:
        response = HttpResponse(status=404)
    else:
        response = HttpResponse(bytes(image), content_type='image/webp')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response
