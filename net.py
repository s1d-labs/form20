"""HTTP for CEO / DEO sites: one requests.Session with certificate checks ON, plus the fixes these servers need.

- Missing intermediate certificates: scrape_hub_client.tls.ca_bundle() + certs/ of this repo.
- Old servers that need TLS legacy renegotiation (Punjab, Rajasthan, West Bengal, MP, Uttarakhand): OP_LEGACY_SERVER_CONNECT.
- Old cipher suites: SECLEVEL=1.
"""
import ssl
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from scrape_hub_client.tls import ca_bundle

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
CERTS = sorted((Path(__file__).resolve().parent / "certs").glob("*.pem"))
_BUNDLE = None


def bundle():
    global _BUNDLE
    if _BUNDLE is None:
        _BUNDLE = ca_bundle(extra_pems=CERTS)
    return _BUNDLE


def tls_context():
    ctx = ssl.create_default_context(cafile=bundle())
    ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    except ssl.SSLError:
        pass
    return ctx


class TLSAdapter(HTTPAdapter):
    def init_poolmanager(self, *a, **kw):
        kw["ssl_context"] = tls_context()
        return super().init_poolmanager(*a, **kw)

    def proxy_manager_for(self, proxy, **kw):
        kw["ssl_context"] = tls_context()
        return super().proxy_manager_for(proxy, **kw)


def session():
    s = requests.Session()
    s.mount("https://", TLSAdapter())
    s.verify = bundle()
    s.headers.update({"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8",
                      "Accept-Language": "en-IN,en;q=0.9"})
    return s


def text_of(r):
    """Response text with a sane encoding (no charset declared -> do not let requests assume Latin-1)."""
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding or "utf-8"
    return r.text
