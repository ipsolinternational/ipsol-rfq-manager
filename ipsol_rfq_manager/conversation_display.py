"""Preserve stored email markup for the isolated conversation viewer only.

The returned HTML remains untrusted. It must pass through the sandboxed email
renderer, never into Desk's DOM or an outgoing message. Composer/history HTML
continues to use Frappe's sanitizer through ``unified_conversations._email_html``.
"""
from html import escape
import re


DISPLAY_FORMAT = "stored-email-html"
_HTML_MARKUP = re.compile(
    r"<(?:!doctype\s+html(?=[\s>])|/?(?:html|head|body|style|meta|link|title|"
    r"p|div|span|br|hr|table|thead|tbody|tfoot|tr|td|th|col|colgroup|"
    r"a|img|picture|source|font|center|b|strong|i|em|u|s|small|sub|sup|"
    r"h[1-6]|blockquote|pre|code|ul|ol|li|dl|dt|dd|section|article|"
    r"header|footer|address|figure|figcaption|o:p)(?=[\s/>]))",
    re.IGNORECASE,
)


def stored_email_html(content):
    """Retain available HTML verbatim; preserve spacing in actual plain text.

    Do not infer CID-to-attachment relationships: Frappe replaces MIME CIDs with
    private File URLs while receiving mail. A remaining CID cannot be resolved
    accurately from an attachment filename alone.
    """
    raw = str(content or "")
    if _HTML_MARKUP.search(raw):
        return raw
    return '<pre style="margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:inherit">' + escape(raw) + "</pre>"
