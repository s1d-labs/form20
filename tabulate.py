"""Task `tabulate` (project form20-tables): one queue item = one file of form20-files.

Downloads the file from the bucket (the hub's read links), then:
  Excel             -> f20parse.parse_xls
  PDF with text     -> f20parse.parse_pdf_text (ENCORE layout; rows kept only when the Form 20 checksums hold)
  PDF scan          -> f20ocr (when an OCR model is available; else the item fails with "needs OCR" and waits)
One record per AC table: {source, state, election, part, file, ac_no, ac_name, electors, candidates, rows, summary, method, quality}.

Local: python tabulate.py --local FILE [source]
"""
import json
import os
import sys
import tempfile
import time

import requests
from scrape_hub_client import HubClient, stop_flag

import f20parse

PROJECT = os.environ.get("SCRAPE_POOL_PROJECT", "")
FILES = os.environ.get("FILES_PROJECT", "form20-files")
DEADLINE = time.time() + float(os.environ.get("SCRAPE_MAX_HOURS", "1")) * 3600 - 300


def text_ok(tables):
    rows = sum(len(t["rows"]) for t in tables)
    bad = sum(t.get("bad_lines", 0) for t in tables)
    return rows >= 3 and rows >= 4 * bad


def tabulate_file(path, ext, allow_ocr=True, source=""):
    """-> (method, tables, note)"""
    if ext in ("xls", "xlsx") or open(path, "rb").read(2) == b"PK":
        return "xls", f20parse.parse_xls(path), None
    tables = []
    try:
        tables = f20parse.parse_pdf_text(path)
    except Exception as e:                                       # noqa: BLE001
        note = f"text parse: {type(e).__name__}: {e}"[:200]
    else:
        note = None
    if tables and text_ok(tables):
        return "text", tables, note
    if not allow_ocr:
        return "needs_ocr", [], note
    import f20ocr                                                # heavy imports only when needed
    return "ocr", f20ocr.ocr_pdf(path, source=source), note


def export_samples(hub, key):
    """Cells of checksum-verified OCR rows, as training data for the next reader: one tar per file in the bucket."""
    import io
    import random
    import tarfile
    import f20ocr
    smp = f20ocr.SAMPLES[:]
    f20ocr.SAMPLES.clear()
    if not smp:
        return
    random.Random(key).shuffle(smp)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        labels = []
        for j, (png, v) in enumerate(smp[:1500]):
            name = f"{j}.png"
            ti = tarfile.TarInfo(name)
            ti.size = len(png)
            tf.addfile(ti, io.BytesIO(png))
            labels.append(json.dumps({"img": name, "text": v}))
        data = ("\n".join(labels) + "\n").encode()
        ti = tarfile.TarInfo("labels.jsonl")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    hub.upload_many([(f"crops/{key.replace('/', '__')}.tar", buf.getvalue(), "application/x-tar")])
    hub.metric("crop_samples", min(len(smp), 1500))


def table_record(meta, method, i, t):
    q = f20parse.quality(t)
    return {k: meta.get(k) for k in ("source", "state", "election", "part", "url", "text", "row", "path")} | {
        "file": meta["rid"], "table": i, "method": method, "ac_no": t.get("ac_no"), "ac_name": t.get("ac_name"),
        "pc_no": t.get("pc_no"), "pc_name": t.get("pc_name"), "kind": t.get("kind"), "electors": t.get("electors"),
        "candidates": t.get("candidates"), "parties": t.get("parties"), "rows": t["rows"], "summary": t.get("summary", []),
        "pages": t.get("pages"), "quality": q}


def main():
    stop = stop_flag()
    hub = HubClient(PROJECT, job_index=int(os.environ.get("SCRAPE_JOB_INDEX", "0")), total_jobs=int(os.environ.get("SCRAPE_TOTAL_JOBS", "1")))
    allow_ocr = os.environ.get("ALLOW_OCR", "1") == "1"
    s = requests.Session()
    try:
        while time.time() < DEADLINE and not stop.is_set():
            if hub.settings.get("paused"):
                time.sleep(30)
                continue
            items = hub.claim(1, steal=True, retry_failed=True)
            if not items:
                break
            item = items[0]
            meta = item["payload"]
            t0 = time.time()
            try:
                proj = meta.get("project") or FILES
                key = meta.get("key") or f"{proj}/{meta['path']}"
                url = hub.read_urls(proj, [key])[key]
                with tempfile.TemporaryDirectory() as d:
                    f = os.path.join(d, "f." + meta["ext"])
                    r = None
                    for attempt in range(6):
                        try:
                            r = s.get(url, timeout=(30, 600))
                            if r.status_code == 200:
                                break
                        except requests.RequestException:          # cut-off downloads from a busy bucket: wait, retry
                            r = None
                        time.sleep(10 * (attempt + 1))
                    if r is None:
                        raise RuntimeError("bucket download failed 6 times")
                    r.raise_for_status()
                    open(f, "wb").write(r.content)
                    method, tables, note = tabulate_file(f, meta["ext"], allow_ocr, meta.get("source") or "")
            except Exception as e:                               # noqa: BLE001
                hub.failure("tabulate", item["key"], f"{type(e).__name__}: {e}"[:300])
                hub.complete([item["key"]], "failed", error=f"{type(e).__name__}: {e}"[:200])
                continue
            if method == "needs_ocr":                         # a scan: left for the OCR pass (queue reset to pending then)
                hub.failure("needs-ocr", item["key"], note or "no usable text layer")
                hub.complete([item["key"]], "done", fetched=0)
                continue
            run_at = int(time.time())                       # build_tables keeps only each file's newest run
            for i, t in enumerate(tables):
                hub.record(f"{item['key']}#{i}", table_record(meta, method, i, t) | {"tab_at": run_at, "n_tables": len(tables)})
            if method == "ocr" and os.environ.get("DUMP_CROPS") == "1":
                export_samples(hub, item["key"])
            hub.metric(f"method_{method}")
            hub.metric("rows", sum(len(t["rows"]) for t in tables))
            hub.metric("t_file_s", time.time() - t0)
            if not tables:
                hub.failure("no-table", item["key"], note or "no rows found")
            hub.complete([item["key"]], "done", fetched=len(tables))
        hub.close()
    except BaseException as e:
        hub.close("failed", f"{type(e).__name__}: {e}"[:200])
        raise


if __name__ == "__main__":
    if sys.argv[1:2] == ["--local"]:
        f = sys.argv[2]
        method, tables, note = tabulate_file(f, f.rsplit(".", 1)[-1].lower())
        for i, t in enumerate(tables):
            print(json.dumps({"table": i, "method": method, "ac_no": t.get("ac_no"), "ac_name": t.get("ac_name"),
                              "quality": f20parse.quality(t), "candidates": t.get("candidates")}, ensure_ascii=False))
        print(method, note, file=sys.stderr)
    else:
        main()
