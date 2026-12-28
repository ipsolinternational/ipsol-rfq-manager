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


# ---------------------------------------------------------------------------
# Readable item descriptions (one style on every document)
#
#   <b>Label:</b> value           top lines (Type, Quantity, Pricing ...)
#   ▸ SECTION                     navy heading
#     • <b>Label:</b> value       one bullet per spec
#
# Old descriptions ("a | b | c", "a; b; c", one paragraph per spec) are laid
# out the same way. Every value is kept; only the item name, which the print
# already shows, is dropped from the top.
# ---------------------------------------------------------------------------

NAVY = "#1f3a6b"
_HEAD_MARK = "\u25b8"
_LI_OPEN = re.compile(r"(?i)<\s*li\b[^>]*>")
_WHOLE_BOLD = re.compile(r"(?is)^\s*(?:<(?!/?(?:b|strong)\b)[^>]+>\s*)*<(b|strong)\b[^>]*>(.*?)</\1\s*>"
                         r"(?:\s*<[^>]+>)*\s*$")
_PIPE = re.compile(r"\s+\|\s+|\s*\|\s*(?=[A-Z0-9(])")
_SEMI = re.compile(r";\s+")


def _text(fragment):
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub("", fragment)).replace("\xa0", " ")).strip()


def _same(a, b):
    norm = lambda s: re.sub(r"[\s\W_]+", "", (s or "").casefold())
    return bool(norm(a)) and norm(a) == norm(b)


def _is_heading(text, bold):
    if text.startswith(_HEAD_MARK):
        return True
    core = text.rstrip(":").strip()
    return bold and len(core) <= 60 and core == core.upper() and any(c.isalpha() for c in core) \
        and ": " not in text


def is_structured(description):
    """Already written in the readable style (bullets or ▸ headings)."""
    d = description or ""
    return bool(_LI_OPEN.search(d)) or _HEAD_MARK in d or "&#9656;" in d


def description_items(description, item_name=None):
    """Description -> [(kind, text)] with kind 'h' (section heading),
    'b' (bold line), 'p' (line) or 'li' (bullet)."""
    raw = _LI_OPEN.sub("\n\x01", description or "")
    raw = _BREAKS.sub("\n", raw)
    out = []
    for seg in raw.split("\n"):
        is_li = seg.lstrip().startswith("\x01")
        seg = seg.replace("\x01", "")
        text = _text(seg)
        if not text:
            continue
        m = _WHOLE_BOLD.match(seg)
        bold = bool(m) and "</b" not in m.group(2).lower() and "</strong" not in m.group(2).lower()
        if is_li:
            out.append(("li", text))
            continue
        if _is_heading(text, bold):
            out.append(("h", text.lstrip(_HEAD_MARK).strip().rstrip(":").upper()))
            continue
        parts = [p.strip() for p in _PIPE.split(text) if p.strip()]
        if len(parts) < 2:
            semi = [p.strip() for p in _SEMI.split(text) if p.strip()]
            parts = semi if len(semi) >= 3 else [text]
        if len(parts) >= 3:
            first = parts[0]
            if ": " not in first and not _same(first, item_name):
                out.append(("b" if bold else "p", first.rstrip(";.")))
            elif ": " in first:
                out.append(("li", first.rstrip(";")))
            out.extend(("li", p.rstrip(";")) for p in parts[1:])
        else:
            out.extend(("b" if bold else "p", p) for p in parts)
    # the print shows the item name; don't repeat it as the first line
    if out and item_name and out[0][0] != "li" and _same(out[0][1], item_name):
        out = out[1:]
    return out


def _label(text):
    e = html.escape(text, quote=False)
    p = text.find(": ")
    if 0 < p < 45 and "http" not in text[:p]:
        return f"<b>{html.escape(text[:p], quote=False)}:</b> {html.escape(text[p + 2:], quote=False)}"
    return e


def render_items(items):
    """[(kind, text)] -> description HTML in the readable style."""
    out, bullets = [], []

    def flush():
        if bullets:
            out.append('<ul style="margin:0 0 4px 0;padding-left:16px">'
                       + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    for kind, text in items:
        if kind == "li":
            bullets.append(_label(text))
            continue
        flush()
        if kind == "h":
            out.append(f'<p style="margin:8px 0 3px 0;color:{NAVY}"><b>&#9656; {html.escape(text, quote=False)}</b></p>')
        elif kind == "b":
            out.append(f'<p style="margin:0 0 2px 0"><b>{html.escape(text, quote=False)}</b></p>')
        else:
            out.append(f'<p style="margin:0 0 2px 0">{_label(text)}</p>')
    flush()
    return "".join(out)


def readable_description(description, item_name=None):
    """The description laid out in the readable style (HTML)."""
    return render_items(description_items(description, item_name))


def readable_chunks(description, item_name=None, first=380, size=650):
    """readable_description split into blocks (as description_chunks) so a long
    specification can run on from one page to the next. A block that starts
    in the middle of a section repeats nothing; bullets simply continue."""
    chunks, current, used, budget = [], [], 0, first
    for item in description_items(description, item_name):
        if current and used + len(item[1]) > budget:
            chunks.append(current)
            current, used, budget = [], 0, size
        current.append(item)
        used += len(item[1]) + 20
    if current:
        chunks.append(current)
    return [render_items(c) for c in chunks] or [""]


def named_description(description, item_name=None, item_code=None):
    """Item name in bold, then the readable description (Commercial Invoice,
    Packing List, Delivery Note ...). The name is left out when it is only the
    item code."""
    show = bool(item_name) and not _same(item_name, item_code)
    body = readable_description(description, item_name if show else None)
    if not show:
        return body
    head = f'<p style="margin:0 0 2px 0"><b>{html.escape(item_name, quote=False)}</b></p>'
    return head + body
