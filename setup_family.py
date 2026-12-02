"""Put this family's projects in the pool. Run by the Setup workflow (GitHub Actions; the hub trusts s1d-labs/form20 through its
OIDC token). Safe to run again: existing queue items are kept."""
from scrape_hub_client import register_project, seed_queue, set_pool, set_probes

from family import FAMILY, PROBES, PROJECTS

print("health checks:", set_probes(FAMILY, PROBES))
for p in PROJECTS:
    register_project(p["name"], title=p["title"], unit_label=p["unit_label"], record_label=p["record_label"],
                     expected_units=len(p["items"]), expected_records=0)
    set_pool(p["name"], FAMILY, p["task"], target=p["target"], env=p["env"], proxy=p.get("proxy"), threads=p.get("threads"),
             delay_ms=p.get("delay_ms"), max_workers=p.get("max_workers"), pool=p.get("pool", True))
    if p["items"]:
        print(p["name"], "queue:", seed_queue(p["name"], p["items"]))
