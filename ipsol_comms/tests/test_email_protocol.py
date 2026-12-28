from ipsol_comms.services.policy import has_quoted_thread, has_signature


def test_signature_and_thread_detection():
    assert not has_signature("<p>Dear Sylvia,</p><p>Please quote.</p>")
    assert has_signature("<p>Thanks</p><p>Best Regards,</p><p>Ahmad</p>")
    assert not has_quoted_thread("<p>Dear Sylvia</p>")
    assert has_quoted_thread("<p>x</p><blockquote>earlier</blockquote>")
    assert has_quoted_thread('<div class="ipsol-quoted-thread">x</div>')


SIG = ('<div style="font-family:Arial;color:#1f3864"><p>Best Regards,</p><p><b>Ahmad Ali Khan</b><br>'
       'Manager - Sales<br><span style="color:#c00000">IPSOL INTERNATIONAL (PRIVATE) LIMITED</span><br>'
       'Office # 316, Room # 02, Al-Hafeez Executive</p><img src="/files/logo.png"></div>')


def test_plain_signoff_does_not_block_saved_signature():
    from ipsol_comms.services.policy import add_signature
    out = add_signature("<p>Dear Shumail Sb.,</p><p>Please see below.</p>\n<p>Best regards,</p>", SIG)
    assert SIG in out                      # saved HTML kept exactly: design, colours, logo
    assert out.lower().count("best regards") == 1   # bare sign-off not doubled
    assert out.startswith("<p>Dear Shumail Sb.,</p><p>Please see below.</p>")


def test_signature_goes_above_quoted_thread_and_old_signatures_do_not_count():
    from ipsol_comms.services.policy import add_signature
    body = ('<p>Dear Sir,</p><p>Noted.</p><p>Best Regards,</p><div class="ipsol-quoted-thread"><hr>'
            '<blockquote>old mail' + SIG + '</blockquote></div>')
    out = add_signature(body, SIG)
    assert out.index(SIG) < out.index("ipsol-quoted-thread")
    assert out.count(SIG) == 2             # new one + the one inside the old thread


def test_signature_not_added_twice():
    from ipsol_comms.services.policy import add_signature
    body = "<p>Dear Sir,</p><p>Noted.</p><p><br></p>" + SIG
    assert add_signature(body, SIG) == body


def test_signoff_inside_sentence_kept():
    from ipsol_comms.services.policy import strip_trailing_signoff
    assert strip_trailing_signoff("<p>Sent with regards.</p>") == "<p>Sent with regards.</p>"
    assert strip_trailing_signoff("<p>Thanks</p><p>Kind Regards,</p><p><br></p>") == "<p>Thanks</p>"
