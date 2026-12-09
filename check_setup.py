"""Run this first:  python check_setup.py
It checks your token, the API and the website, and writes everything to output/check_setup.txt."""
import json

from config import OUTPUT_DIR
from crm_client import CRM, detect_fields
from scraper import scrape

OUTPUT_DIR.mkdir(exist_ok=True)
lines = []


def say(x=""):
    print(x)
    lines.append(str(x))


crm = CRM()
say("== API ==")
if crm.spec:
    for path, ops in crm.spec.get("paths", {}).items():
        say(f"{', '.join(m.upper() for m in ops)}  {path}")
    schemas = (crm.spec.get("components") or {}).get("schemas") or {}
    for name, sch in schemas.items():
        if "account" in name.lower():
            say(f"schema {name}: required={sch.get('required')} fields={list((sch.get('properties') or {}).keys())}")
say(f"update method: {crm.update_method}")

accounts = crm.list_accounts()
say(f"\n== CRM == {len(accounts)} accounts read")
fields = detect_fields(accounts)
say(f"field mapping: {json.dumps(fields)}")
missing = [k for k, v in fields.items() if v is None]
if missing:
    say(f"WARNING: could not find fields for {missing}. Send this file to your AI helper.")
if accounts:
    say("first account:\n" + json.dumps(accounts[0], indent=2, default=str))

say("\n== Website ==")
locations, pages = scrape()
say(f"visited {len(pages)} pages, found {len(locations)} locations")
for u in pages[:40]:
    say(f"  page: {u}")
for l in locations[:8]:
    say(f"  {l['name']} | {l['street']} | {l['city']}, {l['state']} {l['zip']} | {', '.join(l['care'])}")
if not locations:
    say("WARNING: no locations found. Send this file to your AI helper.")

(OUTPUT_DIR / "check_setup.txt").write_text("\n".join(lines))
print("\nSaved to output/check_setup.txt")
