"""Stored markup is a display-only input to the sandboxed email renderer."""
import unittest

from ipsol_rfq_manager.conversation_display import DISPLAY_FORMAT, stored_email_html


class StoredEmailDisplayTests(unittest.TestCase):
    def test_complete_document_preserves_styles_classes_and_table_design(self):
        html = '<!DOCTYPE html><html><head><style>.brand{background:#123456;color:#fff}@media(max-width:600px){.brand{width:100%}}</style></head><body bgcolor="#eeeeee"><table class="brand" width="620" cellpadding="12"><tr><td><font face="Arial" color="#ffcc00">Offer</font></td></tr></table></body></html>'
        self.assertEqual(stored_email_html(html), html)
        self.assertEqual(DISPLAY_FORMAT, "stored-email-html")

    def test_stored_private_image_url_and_fid_are_preserved_exactly(self):
        html = '<p><img src="/private/files/company%20logo.png?fid=abc123" width="180" height="40"></p>'
        self.assertEqual(stored_email_html(html), html)

    def test_unresolved_cid_is_not_guessed_from_a_file_name(self):
        html = '<p><img src="cid:image001@original-message" alt="Original logo"></p>'
        self.assertEqual(stored_email_html(html), html)

    def test_display_source_remains_distinct_from_dom_safe_html(self):
        html = '<div onclick="alert(1)"><script>alert(2)</script><style>.x{color:red}</style>Stored content</div>'
        # This input is deliberately untrusted. The browser sandbox renderer is
        # responsible for filtering it; a second sanitizer here loses styling.
        self.assertEqual(stored_email_html(html), html)

    def test_plain_text_escapes_markup_like_email_addresses_and_preserves_spacing(self):
        html = stored_email_html('From: Buyer <buyer@example.com>\n  Item 1: A & B < 100\n')
        self.assertIn('white-space:pre-wrap', html)
        self.assertIn('Buyer &lt;buyer@example.com&gt;', html)
        self.assertIn('\n  Item 1: A &amp; B &lt; 100\n', html)
        self.assertIn('&lt;a@example.com&gt;', stored_email_html('From: A <a@example.com>'))

    def test_text_with_no_content_and_html_fragment_are_handled(self):
        self.assertEqual(stored_email_html('<h2>Quote</h2>'), '<h2>Quote</h2>')
        self.assertTrue(stored_email_html(None).endswith('></pre>'))


if __name__ == '__main__':
    unittest.main()
