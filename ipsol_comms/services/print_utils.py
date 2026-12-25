"""Print helpers with no frappe import (unit-tested)."""

import html
import re

_BREAKS = re.compile(r"(?i)<\s*(br\s*/?|/p|/div|/li|/tr|/h[1-6])\s*>")
_TAGS = re.compile(r"<[^>]+>")


def description_lines(description):
    """Item description (HTML from the editor) -> plain text lines."""
    text = _BREAKS.sub("\n", description or "")
    text = html.unescape(_TAGS.sub("", text)).replace("\xa0", " ")
    return [line.strip() for line in text.split("\n") if line.strip()]


def description_chunks(description, first=380, size=650):
    """Lines grouped into blocks of about `first` characters (the block printed
    in the item's own row) and then `size` characters each. Every block becomes
    its own table row, so a long specification flows from page 1 onto the next
    page instead of pushing the whole item to page 2."""
    chunks, current, used, budget = [], [], 0, first
    for line in description_lines(description):
        if current and used + len(line) > budget:
            chunks.append(current)
            current, used, budget = [], 0, size
        current.append(line)
        used += len(line) + 20          # a short line still takes a printed line
    if current:
        chunks.append(current)
    return chunks or [[]]
