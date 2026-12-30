"""Derive lightweight, plain-text article previews from CommonMark."""
import re
from uuid import UUID

from markdown_it import MarkdownIt


IMAGE_PATH = re.compile(r'^/api/posts/images/([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})/$')


def article_preview(content, limit=180):
    """Return (bounded readable excerpt, first local image UUID).

    Parse complete Markdown before truncating. Image destinations, inline HTML,
    link URLs, and formatting markers are not included in the excerpt.
    """
    parts = []
    image_id = None
    parser = MarkdownIt('commonmark', {'html': True}).enable(['table', 'strikethrough'])
    for block in parser.parse(content):
        if block.type != 'inline':
            continue
        inline = []
        for token in block.children or []:
            if token.type in ('text', 'code_inline'):
                inline.append(token.content)
            elif token.type in ('softbreak', 'hardbreak', 'image'):
                inline.append(' ')
                if token.type == 'image' and image_id is None:
                    match = IMAGE_PATH.fullmatch(token.attrGet('src') or '')
                    if match:
                        image_id = UUID(match.group(1))
        parts.append(''.join(inline))
    plain = ' '.join(' '.join(parts).split())
    if len(plain) > limit:
        prefix = plain[:limit]
        # Prefer a word boundary without dropping most of a long unbroken word.
        boundary = prefix.rfind(' ')
        if boundary >= limit * 0.75 and plain[limit] != ' ':
            prefix = prefix[:boundary]
        plain = prefix.rstrip() + '…'
    return plain, image_id
