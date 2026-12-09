# Writeup

**Time spent:** _fill in honestly_

## How it works
1. **Scrape.** Crawls every page of the website (skipping the API docs and the CRM browser). Reads
   structured data if the site has it, otherwise finds each "City, ST 12345" on a page and reads the
   name, street and care types around it. The same location seen on several pages is merged by street + zip.
2. **Match.** Addresses are normalized ("Street" = "St", zip to 5 digits). A location matches an account
   when the street number and street are the same and the zip (or city) agrees, or when the name is
   very close in the same city (catches stale addresses). Each account goes to its best location only.
3. **Classify.**
   - Confident match: nothing to change.
   - Match needing a fix: name, address, care offerings or status differ, or the parent is wrong.
   - No CRM account: propose creating one under the Bellhaven parent.
   - In CRM under Bellhaven but not on the website: propose Inactive (reviewer can pick Needs Review).
   - Several accounts match one location: duplicates.
4. **Review.** Every change is a proposal with its evidence. Nothing is written without approval.
5. **Daily, safe re-runs.** Each proposal has a fingerprint stored in `state.db`. Approved or rejected
   fingerprints are never proposed again; approved changes also disappear because the CRM now agrees.
   Pending items the newest run no longer produces are retired. A safety brake stops the run if the
   website returns far fewer locations than expected, so an outage can't queue mass deactivations.

## Decisions and why
- **Which duplicate survives:** the one with billing history first, then the one already under
  Bellhaven, then Active, then most complete, then oldest id. Losers get `duplicate_of_account` =
  survivor, status Inactive, and a note. Copies with open AR are flagged in the evidence.
- **Re-parenting SOP:** revenue > 0 AND AR > 0 → create a new account under Bellhaven and set
  `chow_current_account` on the old one; the old account is otherwise untouched (no field fixes, no note).
  Otherwise the existing account is moved directly.
- **Notes:** every write appends a dated line to the note field, never overwriting earlier notes.
- **Missing from website:** Inactive by default since the operator no longer lists it; Needs Review when
  the evidence suggests it might be mislabeled rather than closed.
- **Website is the source of truth** for name, address and care offerings.

## Things I'd improve with more time
- _your notes_
