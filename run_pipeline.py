"""The daily job: scrape the website, compare with the CRM, queue proposals for review.
It never writes to the CRM. Run it with:  python run_pipeline.py"""
import csv
import json
from datetime import datetime

from config import OUTPUT_DIR, BELLHAVEN_PARENT_ID, MIN_SCRAPE_RATIO
from crm_client import CRM, detect_fields
from matcher import Matcher
from scraper import scrape
import store


def main():
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    OUTPUT_DIR.mkdir(exist_ok=True)

    print("1/4 Scraping the Bellhaven website...")
    locations, pages = scrape()
    print(f"    visited {len(pages)} pages, found {len(locations)} locations")
    with open(OUTPUT_DIR / "website_locations.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "street", "city", "state", "zip", "care_type_for_crm", "website_care_wording", "flags", "source_url"])
        for l in locations:
            w.writerow([l["name"], l["street"], l["city"], l["state"], l["zip"], "; ".join(l["care"]),
                        l.get("care_raw", ""), "; ".join(l["flags"]), l["source_urls"][0]])

    print("2/4 Reading all CRM accounts...")
    crm = CRM()
    accounts = crm.list_accounts()
    fields = detect_fields(accounts)
    print(f"    {len(accounts)} accounts")
    (OUTPUT_DIR / "crm_accounts_snapshot.json").write_text(json.dumps(accounts, indent=2, default=str))

    print("3/4 Matching...")
    m = Matcher(accounts, fields, BELLHAVEN_PARENT_ID)
    print(f"    Bellhaven parent account: {m.label(m.parent)}")
    bh_count = sum(1 for a in accounts if str(m.get(a, "parent")) in m.bh_parent_ids)
    if len(locations) < MIN_SCRAPE_RATIO * bh_count:
        raise SystemExit(f"Stopped: only {len(locations)} website locations vs {bh_count} Bellhaven accounts. "
                         "The website may be down or changed. Nothing was queued.")
    proposals, report = m.run(locations)
    with open(OUTPUT_DIR / "match_report.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["location", "result", "account"])
        w.writeheader()
        w.writerows(report)

    print("4/4 Saving proposals for review...")
    conn = store.connect()
    new = 0
    for p in proposals:
        p["note_field"] = fields.get("note")
        new += store.add_if_new(conn, p, run_id)
    stale = store.supersede_missing(conn, {p["key"] for p in proposals})
    print(f"    {len(proposals)} proposals found, {new} new, {len(proposals) - new} already queued or decided, "
          f"{stale} old ones retired")
    print("Done. Open the review app with:  streamlit run review_app.py")


if __name__ == "__main__":
    main()
