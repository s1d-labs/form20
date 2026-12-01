"""Seed form20-tables with one item per stored file of form20-files (run on the hub host, as postgres; safe to re-run).

    sudo -n -u postgres python3 plan_tables.py [--dry-run] [--source SRC ...] [--text-only]

Payload = what tabulate.py needs: rid, path, ext, source, state, election, part, url, text, row, text_digits, pages.
Duplicate files (same sha256 under one source) are seeded once.
"""
import json
import subprocess
import sys
import zlib

FIELDS = ("key", "path", "ext", "source", "state", "election", "part", "url", "text", "row", "text_digits", "pages", "sha256")


def psql(sql, *args):
    return subprocess.run(["psql", "-d", "scrape_hub", "-Atq", "-v", "ON_ERROR_STOP=1", "-c", sql, *args],
                          capture_output=True, text=True, check=True).stdout


def main():
    dry = "--dry-run" in sys.argv
    text_only = "--text-only" in sys.argv
    srcs = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--source"]
    rows = psql("SELECT json_build_object('rid', record_id, 'project', project, 'd', data)::text FROM records "
                "WHERE project IN ('form20-files', 'form20-files-direct')")
    items, seen = [], set()
    for line in rows.splitlines():
        r = json.loads(line)
        d = r["d"]
        if srcs and d.get("source") not in srcs:
            continue
        if text_only and not (d.get("ext") in ("xls", "xlsx") or (d.get("text_digits") or 0) >= 300):
            continue
        dup = (d.get("source"), d.get("sha256"))
        if dup in seen:
            continue
        seen.add(dup)
        items.append({"key": r["rid"], "payload": {"rid": r["rid"], "project": r["project"], **{k: d.get(k) for k in FIELDS}}})
    print(len(items), "items")
    if dry:
        return
    values = []
    for it in items:
        values.append(json.dumps([it["key"], zlib.crc32(it["key"].encode()) % 1_000_000, it["payload"]], ensure_ascii=False))
    payload = "\n".join(values)
    p = subprocess.run(["psql", "-d", "scrape_hub", "-At", "-v", "ON_ERROR_STOP=1"], input=(
        "BEGIN;\nCREATE TEMP TABLE t (j jsonb) ON COMMIT DROP;\nCOPY t FROM STDIN;\n" +
        payload.replace("\\", "\\\\") + "\n\\.\n" +
        "INSERT INTO queue (project, key, partition_id, payload) SELECT 'form20-tables', j->>0, (j->>1)::int, j->2 FROM t "
        "ON CONFLICT (project, key) DO NOTHING;\nCOMMIT;\n"), capture_output=True, text=True)
    print(p.stdout.strip(), p.stderr.strip()[:500])


if __name__ == "__main__":
    main()
