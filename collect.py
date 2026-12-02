"""Task `collect`: one queue item = one source (state x election, see sources.py).

For the item: discover the source's file links (index pages are kept in the bucket too), then download each file once into the
bucket at files/<source>/<name>-<id>.<ext> and store one record per file (url, link text, bytes, sha256, kind). Files whose record
already exists are skipped, so a retried item resumes. Session-bound links (postbacks, CSRF forms) are downloaded in the same
session that found them.

Run locally without the hub:  python collect.py --local <source id> [--max N] [--save DIR]
"""
import gzip
import hashlib
import json
import os
import re
import sys
import time
from urllib.parse import unquote

from scrape_hub_client import HubClient, LocalHub, stop_flag, timed_request

import net
from sources import BY_ID, discover

PROJECT = os.environ.get("SCRAPE_POOL_PROJECT", "")
# the proxy is for the CEO sites; bucket uploads (signed B2 links) go direct
os.environ["NO_PROXY"] = ",".join(x for x in [os.environ.get("NO_PROXY", ""), "backblazeb2.com", "r2.cloudflarestorage.com"] if x)
os.environ["no_proxy"] = os.environ["NO_PROXY"]
DEADLINE = time.time() + float(os.environ.get("SCRAPE_MAX_HOURS", "1")) * 3600 - 300
MAGIC = [(b"%PDF", "pdf", "application/pdf"), (b"\xd0\xcf\x11\xe0", "xls", "application/vnd.ms-excel"),
         (b"PK\x03\x04", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]
STOP_AFTER_BLOCKS = 6           # consecutive 403/429 on one source: stop it and leave it for a person


def kind_of(body):
    head = body[:1024].lstrip()
    for m, ext, ct in MAGIC:
        if head.startswith(m) or (m == b"%PDF" and m in body[:1024]):
            return ext, ct
    return None, None


def text_layer(body):
    """(digits in the text of the first 3 pages, page count) or (None, None). Scans give ~0 digits."""
    try:
        import io
        import pdfplumber
        with pdfplumber.open(io.BytesIO(body)) as pdf:
            n = sum(len(re.findall(r"\d", p.extract_text() or "")) for p in pdf.pages[:3])
            return n, len(pdf.pages)
    except Exception:                                     # noqa: BLE001  broken xref etc.: decide later
        return None, None


def slug(s, n=60):
    s = re.sub(r"-{2,}", "-", re.sub(r"[^A-Za-z0-9._-]+", "-", s or "")).strip("-.")
    return (s[:n] or "file").strip("-.") or "file"


def file_id(ref):
    key = ref["url"] + ("|" + json.dumps({k: v for k, v in (ref.get("data") or {}).items() if k != "csrfmiddlewaretoken"},
                                         sort_keys=True) if ref.get("data") else "")
    return hashlib.sha1(key.encode()).hexdigest()[:12]


class Fetcher:
    def __init__(self, hub):
        self.hub, self.s = hub, net.session()
        self.blocks = 0

    def req(self, method, url, data=None, timeout=(30, 300), tries=3, headers=None):
        r = None
        for i in range(tries):
            r = timed_request(self.hub, self.s, method, url, data=data, timeout=timeout, allow_redirects=True, headers=headers)
            if r is not None and r.status_code in (403, 429):
                self.blocks += 1
                time.sleep(10 * (i + 1))
                continue
            if r is not None and r.status_code < 500:
                if r.status_code == 200:
                    self.blocks = 0
                return r
            time.sleep(5 * (i + 1))
        return r

    def get(self, url, headers=None, timeout=(15, 60)):
        r = self.req("GET", url, headers=headers, timeout=timeout, tries=2)   # index pages: do not hang on a slow site
        if r is not None and "html" in r.headers.get("content-type", "html"):
            net.text_of(r)
        return r

    def post(self, url, data):
        r = self.req("POST", url, data=data, timeout=(15, 90), tries=2)
        if r is not None and "html" in r.headers.get("content-type", "html"):
            net.text_of(r)
        return r


def save_index(hub, src_id, fx):
    """Keep the HTML of every index page we read (provenance)."""
    pages = getattr(fx, "pages", [])
    files = [(f"index/{src_id}/{hashlib.sha1(u.encode()).hexdigest()[:12]}.html.gz",
              gzip.compress(json.dumps({"url": u, "html": h}, ensure_ascii=False).encode(), mtime=0), "application/gzip")
             for u, h in pages]
    for i in range(0, len(files), 100):
        hub.upload_many(files[i:i + 100])


def run_item(hub, item, stop, max_files=None):
    src = BY_ID[item["payload"]["source"]]
    fx = Fetcher(hub)
    fx.pages = []
    orig_get = fx.get

    def get(url, headers=None, timeout=(15, 60)):
        r = orig_get(url, headers=headers, timeout=timeout)
        if r is not None and r.status_code == 200 and "html" in r.headers.get("content-type", "html"):
            fx.pages.append((url, r.text))
        return r

    logs = []
    try:
        refs = discover(get, fx.post, src, log=logs.append)
    except Exception as e:                                   # noqa: BLE001  discovery failed: retry later, a few times
        try:
            save_index(hub, src["id"], fx)                   # keep what the site answered, to see why
        except Exception:                                    # noqa: BLE001
            pass
        hub.failure("discover", src["id"], f"{type(e).__name__}: {e}"[:300])
        return "failed", f"discover: {type(e).__name__}: {e}"[:200], 0
    save_index(hub, src["id"], fx)
    if not refs:
        hub.failure("no-files", src["id"], "; ".join(logs)[:300] or "no file links found")
        return "done", None, 0
    hub.clear_failure("discover", src["id"]) if hasattr(hub, "clear_failure") else None
    ids = {f"{src['id']}/{file_id(r)}": r for r in refs}
    try:
        known = set(hub.known(list(ids))) if hasattr(hub, "known") else set()
    except Exception as e:                                       # noqa: BLE001  older/test hub: no skip list
        print("known-records unavailable:", str(e)[:120], file=sys.stderr)
        known = set()
    todo = [(rid, r) for rid, r in ids.items() if rid not in known]
    if max_files is not None:
        todo = todo[:max_files]
    got = 0
    for n, (rid, ref) in enumerate(todo):
        if stop.is_set() or time.time() > DEADLINE:
            return "failed", f"time up after {got} of {len(todo)} files (resumes)", got
        if fx.blocks >= STOP_AFTER_BLOCKS:
            hub.failure("blocked", src["id"], f"{fx.blocks} refusals (403/429) in a row; stopped for a person to check")
            return "done", None, got
        r = fx.req(ref["method"], ref["url"], data=ref.get("data"))
        status = getattr(r, "status_code", None)
        body = r.content if r is not None and status == 200 else b""
        ext, ctype = kind_of(body) if body else (None, None)
        meta = {"source": src["id"], "state": src["state"], "election": src["election"], "part": src.get("part", "I"),
                "url": ref["url"], "method": ref["method"], "text": ref.get("text", ""), "row": ref.get("row", ""),
                "section": ref.get("section"), "from": ref.get("from"), "ac_hint": ref.get("ac"),
                "final_url": getattr(r, "url", None), "status": status}
        if not ext:
            hub.failure("file", rid, f"HTTP {status}, {len(body)} bytes, {(r.headers.get('content-type') if r is not None else '')}",
                        url=ref["url"])
            continue
        base = unquote(os.path.basename(re.sub(r"\?.*", "", ref["url"])))
        name = slug(os.path.splitext(base)[0] if ref["method"] == "GET" else ref.get("text"))
        if name in ("ViewFile", "DownLoadDocument", "file") or re.fullmatch(r"[A-Za-z0-9_-]{30,}", name or ""):
            name = slug(ref.get("text") or ref.get("row"), 40)
        path = f"files/{src['id']}/{name}-{rid.split('/')[-1]}.{ext}"
        up = hub.upload_many([(path, body, ctype)])[0]
        text_digits = pages = None
        if ext == "pdf":
            text_digits, pages = text_layer(body)
        hub.record(rid, {**meta, "key": up.get("key", path), "path": path, "bytes": len(body), "sha256": up.get("sha256") or
                         hashlib.sha256(body).hexdigest(), "ext": ext, "content_type": r.headers.get("content-type"),
                         "text_digits": text_digits, "pages": pages})
        hub.metric("files_saved")
        got += 1
        time.sleep(max(0.5, hub.settings.get("delay_ms", 1000) / 1000))
    return "done", None, got


def main():
    stop = stop_flag()
    hub = HubClient(PROJECT, job_index=int(os.environ.get("SCRAPE_JOB_INDEX", "0")), total_jobs=int(os.environ.get("SCRAPE_TOTAL_JOBS", "1")))
    try:
        while time.time() < DEADLINE and not stop.is_set():
            if hub.settings.get("paused"):
                time.sleep(30)
                continue
            items = hub.claim(1, steal=True, retry_failed=True)
            if not items:
                break
            item = items[0]
            if item["payload"]["source"] not in BY_ID:
                hub.complete([item["key"]], "failed", error="unknown source")
                continue
            status, err, got = run_item(hub, item, stop)
            if status == "failed" and err and err.startswith("discover") and item.get("attempts", 0) >= 4:
                status = "done"                                    # leave it in failures for a person; stop retrying
            if err:
                hub.complete([item["key"]], status, error=err, fetched=got)
            else:                                              # the hub refuses error=null
                hub.complete([item["key"]], status, fetched=got)
        hub.close()
    except BaseException as e:
        hub.close("failed", f"{type(e).__name__}: {e}"[:200])
        raise


def local(src_id, max_files, save):
    hub = LocalHub(save_dir=save)
    stop = stop_flag()
    status, err, got = run_item(hub, {"key": src_id, "payload": {"source": src_id}}, stop, max_files=max_files)
    print(json.dumps({"failures": getattr(hub, 'failures', None)}, default=str)[:3000], file=sys.stderr)
    print(json.dumps({"status": status, "error": err, "files": got, "counts": hub.counts}), file=sys.stderr)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--local"]:
        a = sys.argv[2:]
        mx = int(a[a.index("--max") + 1]) if "--max" in a else 2
        sv = a[a.index("--save") + 1] if "--save" in a else None
        local(a[0], mx, sv)
    else:
        main()
