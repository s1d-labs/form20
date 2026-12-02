"""Projects of the form20 family: Form 20 (polling-station-wise result sheets) of every state and UT, LS 2024 + latest assembly
election. One queue item per source (state x election); sources.py says where each one is."""
import json
from pathlib import Path

from sources import SOURCES

FAMILY = json.loads((Path(__file__).parent / "scrape.json").read_text())["family"]

# small single-file sources first, so a check run (`scrape-check --items 2`) is quick
FIRST = ["mz-ls2024-p2", "tr-ls2024-p2"]
ORDER = FIRST + [s["id"] for s in SOURCES if s["id"] not in FIRST]
DIRECT = ["up-ls2024", "up-ae2022", "an-ls2024", "gj-ae2022", "gj-ls2024", "tg-ae2023", "nl-ae2023", "nl-ls2024-p2"]

PROJECTS = [
    {
        "name": f"{FAMILY}-files",
        "title": "Form 20 files (all India): CEO/DEO result sheets into the bucket, one record per file",
        "task": "collect3",                    # new name = running jobs fetch the current code
        "target": "ceo-sites",                 # many hosts; one worker per source, sequential downloads inside it
        "env": {},
        "proxy": "IN",                         # most CEO sites are .gov.in / .nic.in: run from Indian IPs
        "threads": 1, "delay_ms": 1500, "max_workers": 12,
        "unit_label": "source", "record_label": "file",
        "items": [{"key": sid, "payload": {"source": sid}} for sid in ORDER],
    },
    {
        # sources whose sites did not answer through the Indian proxies: try GitHub's runners directly
        "name": f"{FAMILY}-files-direct",
        "title": "Form 20 files, sources fetched without the proxy (sites that refuse the proxy IPs)",
        "task": "collect3",
        "target": "ceo-sites-direct",
        "env": {},
        "threads": 1, "delay_ms": 1500, "max_workers": 4,
        "unit_label": "source", "record_label": "file",
        "items": [{"key": sid, "payload": {"source": sid}} for sid in DIRECT],
    },
    {
        "name": f"{FAMILY}-tables",
        "title": "Form 20 tables: each file of form20-files parsed (text, Excel) or OCR'd into polling-station rows",
        "task": "tabulate9",                   # new name = running jobs fetch the current code (runner refetch rule)
        "target": "bucket",                    # reads only the family's bucket, never the CEO sites
        "env": {"FILES_PROJECT": f"{FAMILY}-files", "ALLOW_OCR": "1", "DUMP_CROPS": "1"},
        "threads": 1, "max_workers": 16, "pool": False,     # OCR runs on the Vast box; GitHub runners keep collecting
        "unit_label": "file", "record_label": "AC table",
        "items": [],                           # seeded from form20-files records (plan_tables.py)
    },
]

PROBES = []
