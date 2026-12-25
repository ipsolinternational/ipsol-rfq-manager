from ipsol_comms.services.policy import has_quoted_thread, has_signature


def test_signature_and_thread_detection():
    assert not has_signature("<p>Dear Sylvia,</p><p>Please quote.</p>")
    assert has_signature("<p>Thanks</p><p>Best Regards,</p><p>Ahmad</p>")
    assert not has_quoted_thread("<p>Dear Sylvia</p>")
    assert has_quoted_thread("<p>x</p><blockquote>earlier</blockquote>")
    assert has_quoted_thread('<div class="ipsol-quoted-thread">x</div>')
