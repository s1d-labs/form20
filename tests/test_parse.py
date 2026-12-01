"""Pure-function tests (no network)."""
import sources
from collect import file_id, kind_of, slug


def test_anchors_row_and_backslash():
    html = '<table><tr><td>155-Dasarahalli.pdf</td><td><a href="\\uploads\\a b.pdf">View</a></td></tr></table>'
    (u, text, row), = sources.anchors("https://x.gov.in/327/_gallery_/en", html)
    assert u == "https://x.gov.in/uploads/a%20b.pdf" and text == "View" and "155-Dasarahalli" in row


def test_tripura_prefix():
    assert sources.clean_url("https://ceotripura.nic.in/result-in-20", "/index.php/sites/default/files/a.pdf") == \
        "https://ceotripura.nic.in/sites/default/files/a.pdf"


def test_kind_and_ids():
    assert kind_of(b"%PDF-1.7 ...")[0] == "pdf"
    assert kind_of(b"\xd0\xcf\x11\xe0\xa1\xb1")[0] == "xls"
    assert kind_of(b"<html>")[0] is None
    assert file_id({"url": "u"}) == file_id({"url": "u", "data": None})
    assert slug("01 - Valmiki Nagar") == "01-Valmiki-Nagar"


def test_sources_unique():
    ids = [s["id"] for s in sources.SOURCES]
    assert len(ids) == len(set(ids))
    for s in sources.SOURCES:
        assert s["kind"] in ("links", "urls", "pattern", "custom")
        if s["kind"] == "custom":
            assert s["fn"] in sources.CUSTOM
