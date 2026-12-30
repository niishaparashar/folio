from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponse
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes, renderer_classes, throttle_classes
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework_simplejwt.authentication import JWTStatelessUserAuthentication

from .image_assets import ImageUploadError, prepare_image
from .models import PostImage


class WebPImageRenderer(BaseRenderer):
    media_type = 'image/webp'
    format = 'webp'
    charset = None
    render_style = 'binary'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        # The actual image is returned directly as HttpResponse.
        return b''


class ImageUploadThrottle(UserRateThrottle):
    scope = 'post_image_upload'
    rate = '10/min'


class ImageReadAuthentication(JWTStatelessUserAuthentication):
    """An invalid bearer gets no private access, just like an anonymous request."""

    def authenticate(self, request):
        try:
            return super().authenticate(request)
        except AuthenticationFailed:
            # For image reads, never disclose private image existence with a 401.
            return None


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser])
@throttle_classes([AnonRateThrottle, UserRateThrottle, ImageUploadThrottle])
def upload_image(request):
    try:
        content_length = int(request.META.get('CONTENT_LENGTH') or 0)
    except (ValueError, TypeError):
        return Response({'error': 'Invalid upload length.'}, status=status.HTTP_400_BAD_REQUEST)
    if content_length > 6 * 1024 * 1024:
        return Response({'error': 'Images must be 5 MiB or smaller.'}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    uploads = request.FILES.getlist('image')
    if len(request.FILES) != 1 or len(uploads) != 1:
        return Response({'error': 'Upload exactly one image.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        data = prepare_image(uploads[0])
    except ImageUploadError as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    image = PostImage.objects.create(owner_id=int(request.user.id), data=data)
    return Response({
        'id': str(image.pk),
        'url': reverse('post_image', kwargs={'image_id': image.pk}),
    }, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([AllowAny])
@authentication_classes([ImageReadAuthentication])
@renderer_classes([JSONRenderer, WebPImageRenderer])
def post_image(request, image_id):
    owner_id = getattr(request.user, 'id', None) if request.user.is_authenticated else None
    try:
        owner_id = int(owner_id) if owner_id is not None else None
    except (ValueError, TypeError, OverflowError):
        owner_id = None

    # One database query checks access and fetches the binary, avoiding an
    # existence check that could race with removal of the last published link.
    public = PostImage.posts.through.objects.filter(postimage_id=OuterRef('pk'))
    image = PostImage.objects.filter(pk=image_id).annotate(
        is_public=Exists(public),
    ).filter(Q(owner_id=owner_id) | Q(is_public=True)).first()

    if image is None:
        response = HttpResponse(status=status.HTTP_404_NOT_FOUND)
    else:
        response = HttpResponse(bytes(image.data), content_type='image/webp')
        response['Content-Disposition'] = f'inline; filename="{image.pk}.webp"'
    # Public status can be revoked when a post is edited/deleted. Avoid stale
    # cached binaries (including from authenticated reads) and MIME sniffing.
    response['Cache-Control'] = 'no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    patch_vary_headers(response, ['Authorization'])
    return response
