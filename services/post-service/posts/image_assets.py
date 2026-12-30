"""Owned image upload, storage and publication association helpers."""
from io import BytesIO
import re
import struct
from uuid import UUID

from markdown_it import MarkdownIt
from PIL import Image, ImageOps
from rest_framework.exceptions import ValidationError

from .models import PostImage


MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_INPUT_PIXELS = 25_000_000
MAX_INPUT_DIMENSION = 16_384
MAX_OUTPUT_DIMENSION = 1920
ALLOWED_FORMATS = ('JPEG', 'PNG', 'WEBP')
IMAGE_URL_PREFIX = '/api/posts/images/'
IMAGE_PATH = re.compile(
    r'^/api/posts/images/([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})/$'
)


class ImageUploadError(ValueError):
    pass


def _check_header(image):
    if image.format not in ALLOWED_FORMATS:
        raise ImageUploadError('Upload a JPEG, PNG or WebP image.')
    width, height = image.size
    if min(width, height) <= 0 or max(width, height) > MAX_INPUT_DIMENSION or width * height > MAX_INPUT_PIXELS:
        raise ImageUploadError('Image dimensions exceed the safe decoding limit (25 megapixels, 16,384 pixels per side).')
    if getattr(image, 'is_animated', False) or getattr(image, 'n_frames', 1) != 1:
        raise ImageUploadError('Animated images are not supported.')


def prepare_image(uploaded):
    """Bound input and decoded size, then store only a newly encoded still WebP."""
    if not uploaded.size:
        raise ImageUploadError('Choose a non-empty image.')
    if uploaded.size > MAX_IMAGE_BYTES:
        raise ImageUploadError('Image must be at most 5 MiB.')
    try:
        raw = uploaded.read(MAX_IMAGE_BYTES + 1)
        if not raw:
            raise ImageUploadError('Choose a non-empty image.')
        if len(raw) > MAX_IMAGE_BYTES:
            raise ImageUploadError('Image must be at most 5 MiB.')

        # verify() checks the container without trusting its file name or MIME.
        with Image.open(BytesIO(raw), formats=ALLOWED_FORMATS) as probe:
            _check_header(probe)
            probe.verify()

        # verify() leaves the image unusable. Re-open and force full decoding.
        with Image.open(BytesIO(raw), formats=ALLOWED_FORMATS) as image:
            _check_header(image)
            image.load()
            ImageOps.exif_transpose(image, in_place=True)
            image.thumbnail((MAX_OUTPUT_DIMENSION, MAX_OUTPUT_DIMENSION), Image.Resampling.LANCZOS)
            mode = 'RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB'
            with image.convert(mode) as converted:
                # A fresh image has no EXIF, ICC profile, XMP, or other source metadata.
                with Image.new(mode, converted.size) as clean:
                    clean.paste(converted)
                    buffer = BytesIO()
                    clean.save(buffer, format='WEBP', quality=85, method=4)
                    if buffer.tell() > MAX_IMAGE_BYTES:
                        raise ImageUploadError('Processed image is too large. Choose a smaller image.')
                    return buffer.getvalue()
    except ImageUploadError:
        raise
    except Image.DecompressionBombError as exc:
        raise ImageUploadError('Image dimensions exceed the safe decoding limit.') from exc
    except (OSError, ValueError, TypeError, SyntaxError, RuntimeError, OverflowError, EOFError, struct.error) as exc:
        raise ImageUploadError('Could not decode the image. Upload a valid JPEG, PNG or WebP image.') from exc


def referenced_image_ids(content):
    """Recognize actual CommonMark image nodes only (not code, HTML or plain URLs)."""
    image_ids = set()
    # Keep HTML as raw, inert parser tokens just as ReactMarkdown skipHtml does;
    # never interpret Markdown-looking text inside HTML comments or blocks.
    for block in MarkdownIt('commonmark', {'html': True}).parse(content):
        for token in block.children or []:
            if token.type != 'image':
                continue
            source = token.attrGet('src')
            if not source or not source.startswith(IMAGE_URL_PREFIX):
                continue
            match = IMAGE_PATH.fullmatch(source)
            if not match:
                raise ValidationError({'content': 'Invalid uploaded image URL. Insert the image again.'})
            image_ids.add(UUID(match.group(1)))
    return image_ids


def sync_post_images(post):
    """Call within the transaction that creates/edits a published post."""
    references = referenced_image_ids(post.content)
    owned = set(PostImage.objects.filter(
        owner_id=post.author_id, pk__in=references
    ).values_list('pk', flat=True))
    foreign = references - owned
    if foreign:
        public_foreign = set(PostImage.objects.filter(
            pk__in=foreign, posts__isnull=False
        ).values_list('pk', flat=True))
        if foreign - public_foreign:
            # A single generic error avoids revealing whether another user's
            # private image exists. Foreign public images remain mere links.
            raise ValidationError({'content': 'An uploaded image is unavailable. Use your own upload or a public image.'})
    post.images.set(owned)
