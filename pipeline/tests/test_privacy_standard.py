import hashlib

import build_site as bs


def test_shared_privacy_section_sha256_and_inclusion() -> None:
    raw = bs.SHARED_PRIVACY_PATH.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == bs.SHARED_PRIVACY_SHA256
    shared_text = raw.decode("utf-8")
    html = bs.privacy_page()
    assert html.count(shared_text) == 1
    assert '<section id="about-this-site">' in html
    assert html.index(shared_text) < html.index('<section id="about-this-site">')
    assert "We are not responsible for anything published by anyone else" not in html
