"""Step 2: link each website location to CRM accounts and decide what should change."""
import hashlib
import json

from normalize import clean, norm_street, street_number, zip5, core_name, sim, care_set, num
from scraper import location_key

KIND_LABELS = {
    "update": "Fix account details",
    "reparent": "Move to Bellhaven parent",
    "chow": "Change of ownership (new account, keep old for billing)",
    "create": "New location, no CRM account yet",
    "duplicate": "Duplicate account",
    "missing": "In CRM under Bellhaven, not on website",
}


def _key(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _money(x):
    return f"${num(x):,.2f}"


class Matcher:
    def __init__(self, accounts, F, parent_override=None):
        self.F = F
        self.accounts = accounts
        self.by_id = {self.id(a): a for a in accounts}
        self.children = {}
        for a in accounts:
            p = self.get(a, "parent")
            if p not in (None, ""):
                self.children.setdefault(str(p), []).append(a)
        self._pick_parent(parent_override)

    # ---- small helpers -------------------------------------------------------------
    def get(self, a, logical):
        field = self.F.get(logical)
        return a.get(field) if field else None

    def id(self, a):
        return str(self.get(a, "id"))

    def label(self, a):
        return f"{self.get(a, 'name')} (id {self.id(a)})" if a else "none"

    def _pick_parent(self, override):
        top = [a for a in self.accounts if self.get(a, "parent") in (None, "")]
        bh = [a for a in top if "bellhaven" in clean(self.get(a, "name"))]
        with_kids = [a for a in bh if self.children.get(self.id(a))]
        pool = with_kids or bh
        if override is not None:
            self.parent = self.by_id[str(override)]
        elif pool:
            self.parent = max(pool, key=lambda a: (len(self.children.get(self.id(a), [])),
                                                   sim(clean(self.get(a, "name")), "bellhaven senior living")))
        else:
            raise SystemExit("Could not find a Bellhaven parent account. Set BELLHAVEN_PARENT_ID in config.py.")
        self.parent_id = self.id(self.parent)
        pname = clean(self.get(self.parent, "name"))
        self.alt_parents = [a for a in with_kids if self.id(a) != self.parent_id
                            and sim(pname, clean(self.get(a, "name"))) >= 0.8]
        self.bh_parent_ids = {self.parent_id} | {self.id(a) for a in self.alt_parents}
        # Accounts that are parent companies (have children) are not facilities.
        self.company_ids = {pid for pid in self.children if pid in self.by_id}

    def matchable(self, a):
        if self.id(a) in self.company_ids:
            return False
        if self.get(a, "dup") not in (None, "", 0):
            return False
        if self.get(a, "chow") not in (None, "", 0):
            return False
        return True

    # ---- scoring -------------------------------------------------------------------
    def score(self, loc, a):
        street_sim = sim(norm_street(loc["street"]), norm_street(self.get(a, "street")))
        same_number = street_number(loc["street"]) and street_number(loc["street"]) == street_number(self.get(a, "street"))
        same_zip = zip5(loc["zip"]) and zip5(loc["zip"]) == zip5(self.get(a, "zip"))
        same_city = clean(loc["city"]) == clean(self.get(a, "city")) and \
            clean(loc["state"]) == clean(self.get(a, "state"))
        name_sim = sim(core_name(loc["name"]), core_name(self.get(a, "name")))
        address_match = bool(same_number and street_sim >= 0.75 and (same_zip or (same_city and street_sim >= 0.9)))
        name_match = bool(name_sim >= 0.88 and same_city)
        reasons = []
        if address_match:
            reasons.append(f"same street address ({street_sim:.0%} similar){'' if same_zip else ', zip differs'}")
        if name_sim >= 0.6:
            reasons.append(f"name {name_sim:.0%} similar")
        if same_city:
            reasons.append("same city and state")
        total = (50 if address_match else 0) + (30 if name_match else 0) + 20 * name_sim + 10 * street_sim
        return {"match": address_match or name_match, "address_match": address_match,
                "name_match": name_match, "score": round(total, 1), "reasons": reasons}

    def survivor_rank(self, a, sc):
        filled = sum(1 for k in ("name", "street", "city", "state", "zip") if self.get(a, k))
        try:
            age = -int(self.id(a))
        except ValueError:
            age = 0
        return (num(self.get(a, "revenue")) > 0, num(self.get(a, "revenue")),
                str(self.get(a, "parent")) in self.bh_parent_ids, self.get(a, "status") == "Active",
                sc["address_match"], filled, age)

    # ---- proposals -----------------------------------------------------------------
    def account_snapshot(self, a):
        parent = self.by_id.get(str(self.get(a, "parent")))
        return {"id": self.id(a), "name": self.get(a, "name"), "street": self.get(a, "street"),
                "city": self.get(a, "city"), "state": self.get(a, "state"), "zip": self.get(a, "zip"),
                "care": self.get(a, "care"), "parent": self.label(parent) if parent else "none",
                "status": self.get(a, "status"), "lifetime_revenue": _money(self.get(a, "revenue")),
                "outstanding_ar": _money(self.get(a, "ar"))}

    def new_account_payload(self, loc, note):
        F = self.F
        payload = {F["name"]: loc["name"], F["street"]: loc["street"], F["city"]: loc["city"],
                   F["state"]: loc["state"], F["zip"]: loc["zip"], F["parent"]: self.get(self.parent, "id"), F["status"]: "Active"}
        if F.get("note"):
            payload[F["note"]] = note
        if F.get("care") and loc["care"]:
            sample = next((self.get(a, "care") for a in self.accounts if self.get(a, "care")), "")
            payload[F["care"]] = loc["care"] if isinstance(sample, list) else loc["care"][0]
        from config import CREATE_EXTRA_FIELDS
        payload.update(CREATE_EXTRA_FIELDS)
        return {k: v for k, v in payload.items() if k}

    def field_diffs(self, loc, a):
        F, rows, changes = self.F, [], {}

        def add(logical, current, proposed, why):
            if F.get(logical):
                changes[F[logical]] = proposed
                rows.append({"field": logical, "current": current, "proposed": proposed, "why": why})

        if loc["name"] and clean(loc["name"]) != clean(self.get(a, "name")):
            add("name", self.get(a, "name"), loc["name"], "Website shows a different name (likely renamed)")
        if loc["street"] and norm_street(loc["street"]) != norm_street(self.get(a, "street")):
            add("street", self.get(a, "street"), loc["street"], "Website street address differs")
        if loc["city"] and clean(loc["city"]) != clean(self.get(a, "city")):
            add("city", self.get(a, "city"), loc["city"], "Website city differs")
        if loc["state"] and clean(loc["state"]) != clean(self.get(a, "state")):
            add("state", self.get(a, "state"), loc["state"], "Website state differs")
        if loc["zip"] and zip5(loc["zip"]) != zip5(self.get(a, "zip")):
            add("zip", self.get(a, "zip"), loc["zip"], "Website zip differs")
        current = self.get(a, "care")
        if loc["care"] and F.get("care"):
            if isinstance(current, list):
                if set(loc["care"]) != care_set(current):
                    add("care", current, loc["care"], "Care offerings on website differ")
            elif not (care_set(current) & set(loc["care"])):
                # CRM holds one care type: only change it if it is not offered at all on the website
                add("care", current, loc["care"][0],
                    f"Website offers {', '.join(loc['care'])} (worded '{loc.get('care_raw', '')}'); "
                    f"CRM value is not among them")
        if self.get(a, "status") != "Active":
            add("status", self.get(a, "status"), "Active", "Location is listed on the website, so it is operating")
        return changes, rows

    def run(self, locations):
        F = self.F
        proposals, report = [], []
        candidates = [a for a in self.accounts if self.matchable(a)]

        # 1. score every location against every account, give each account to its best location
        best_for_account = {}
        scores = {}
        for li, loc in enumerate(locations):
            for a in candidates:
                sc = self.score(loc, a)
                scores[(li, self.id(a))] = sc
                if sc["match"]:
                    cur = best_for_account.get(self.id(a))
                    if cur is None or sc["score"] > scores[(cur, self.id(a))]["score"]:
                        best_for_account[self.id(a)] = li

        matched_ids = set()
        for li, loc in enumerate(locations):
            lkey = location_key(loc)
            evidence_loc = {k: loc[k] for k in ("name", "street", "city", "state", "zip", "care", "care_raw", "flags",
                                                 "names_seen", "source_urls") if k in loc}
            matches = [self.by_id[aid] for aid, l in best_for_account.items() if l == li]
            if not matches:
                near = sorted(candidates, key=lambda a: -scores[(li, self.id(a))]["score"])[:1]
                note = f"Created from Bellhaven website listing ({loc['source_urls'][0]})."
                ev = ["No CRM account shares this address, or this name in the same city."]
                if near:
                    sc = scores[(li, self.id(near[0]))]
                    ev.append(f"Closest CRM account was {self.label(near[0])}, score {sc['score']}: "
                              f"{', '.join(sc['reasons']) or 'nothing in common'}. Not close enough to match.")
                proposals.append({"key": _key("create", lkey), "kind": "create", "account_id": None,
                                  "title": f"Create account: {loc['name']}", "location": evidence_loc,
                                  "payload": self.new_account_payload(loc, note), "evidence": ev})
                report.append({"location": loc["name"], "result": "No CRM account yet", "account": ""})
                continue

            ranked = sorted(matches, key=lambda a: self.survivor_rank(a, scores[(li, self.id(a))]), reverse=True)
            survivor, losers = ranked[0], ranked[1:]
            matched_ids |= {self.id(a) for a in matches}
            sv_sc = scores[(li, self.id(survivor))]
            fixes = []

            for loser in losers:
                l_sc = scores[(li, self.id(loser))]
                ev = [f"Both accounts match the website listing '{loc['name']}'.",
                      f"Survivor {self.label(survivor)}: {', '.join(sv_sc['reasons'])}.",
                      f"This copy {self.label(loser)}: {', '.join(l_sc['reasons'])}.",
                      "Survivor chosen by: billing history first, then already under Bellhaven, "
                      "then Active status, then most complete data, then oldest id."]
                if num(self.get(loser, "ar")) > 0:
                    ev.append(f"Warning: this copy has outstanding AR of {_money(self.get(loser, 'ar'))}. "
                              "Billing may need to know.")
                changes = {F["dup"]: self.get(survivor, "id"), F["status"]: "Inactive"}
                proposals.append({
                    "key": _key("duplicate", self.id(loser), self.id(survivor)), "kind": "duplicate",
                    "account_id": self.id(loser), "title": f"Mark duplicate: {self.get(loser, 'name')}",
                    "location": evidence_loc, "current": self.account_snapshot(loser),
                    "other": self.account_snapshot(survivor), "changes": changes,
                    "rows": [{"field": "duplicate_of_account", "current": self.get(loser, "dup"),
                              "proposed": self.get(survivor, "id"), "why": "Points to surviving account"},
                             {"field": "status", "current": self.get(loser, "status"), "proposed": "Inactive",
                              "why": "Duplicates are retired, not deleted"}],
                    "note_add": f"Duplicate of account {self.id(survivor)} ({self.get(survivor, 'name')}); "
                                "both match the same website location.",
                    "evidence": ev})
                fixes.append("duplicate")

            wrong_parent = str(self.get(survivor, "parent")) != self.parent_id
            sop_chow = wrong_parent and num(self.get(survivor, "revenue")) > 0 and num(self.get(survivor, "ar")) > 0
            if wrong_parent:
                cur_parent = self.by_id.get(str(self.get(survivor, "parent")))
                rev, ar = self.get(survivor, "revenue"), self.get(survivor, "ar")
                sop = (f"SOP check: lifetime revenue {_money(rev)}, outstanding AR {_money(ar)}. ")
                ev = [f"Website lists this location as a Bellhaven community ({loc['source_urls'][0]}).",
                      f"Match: {', '.join(sv_sc['reasons'])}.",
                      f"Current parent: {self.label(cur_parent) if cur_parent else 'none'}. "
                      f"Correct parent: {self.label(self.parent)}."]
                if sop_chow:
                    ev.append(sop + "Both are above zero, so the old account must stay exactly as it is. "
                              "We create a new account under Bellhaven and point the old one to it "
                              "with chow_current_account.")
                    note = (f"Created by change of ownership from account {self.id(survivor)} "
                            f"({self.get(survivor, 'name')}), which is kept for billing history.")
                    proposals.append({
                        "key": _key("chow", self.id(survivor), self.parent_id), "kind": "chow",
                        "account_id": self.id(survivor), "title": f"Change of ownership: {loc['name']}",
                        "location": evidence_loc, "current": self.account_snapshot(survivor),
                        "payload": self.new_account_payload(loc, note), "chow_field": F["chow"],
                        "evidence": ev})
                    fixes.append("change of ownership")
                else:
                    ev.append(sop + "At least one is zero, so the SOP allows moving the existing account directly.")
                    proposals.append({
                        "key": _key("reparent", self.id(survivor), self.parent_id), "kind": "reparent",
                        "account_id": self.id(survivor), "title": f"Move to Bellhaven: {self.get(survivor, 'name')}",
                        "location": evidence_loc, "current": self.account_snapshot(survivor),
                        "changes": {F["parent"]: self.get(self.parent, "id")},
                        "rows": [{"field": "parent", "current": self.label(cur_parent) if cur_parent else "none",
                                  "proposed": self.label(self.parent), "why": "Website lists it as Bellhaven"}],
                        "note_add": f"Re-parented to Bellhaven ({self.parent_id}) from "
                                    f"{self.label(cur_parent) if cur_parent else 'no parent'}; "
                                    "listed on Bellhaven website. SOP: no revenue history or no open AR.",
                        "evidence": ev})
                    fixes.append("re-parent")

            if not sop_chow:  # in a change of ownership the old account must not be touched
                changes, rows = self.field_diffs(loc, survivor)
                if changes:
                    proposals.append({
                        "key": _key("update", self.id(survivor), changes), "kind": "update",
                        "account_id": self.id(survivor), "title": f"Update details: {self.get(survivor, 'name')}",
                        "location": evidence_loc, "current": self.account_snapshot(survivor),
                        "changes": changes, "rows": rows,
                        "note_add": "Updated to match Bellhaven website: " + ", ".join(r["field"] for r in rows) + ".",
                        "evidence": [f"Match: {', '.join(sv_sc['reasons'])}.",
                                     f"Website page: {loc['source_urls'][0]}"]})
                    fixes.append("detail fix")
            report.append({"location": loc["name"],
                           "result": "Match, needs fix: " + ", ".join(fixes) if fixes else "Confident match",
                           "account": self.label(survivor)})

        # 2. Bellhaven accounts that the website no longer shows
        for a in self.accounts:
            if (str(self.get(a, "parent")) in self.bh_parent_ids and self.id(a) not in matched_ids
                    and self.matchable(a) and self.get(a, "status") not in ("Inactive", "Needs Review")):
                best = max(range(len(locations)), key=lambda i: scores.get((i, self.id(a)), {"score": 0})["score"],
                           default=None)
                ev = ["This account sits under Bellhaven but no website location matches its address or name."]
                if best is not None and (best, self.id(a)) in scores:
                    sc = scores[(best, self.id(a))]
                    ev.append(f"Closest website location: {locations[best]['name']} (score {sc['score']}).")
                looks_bh = "bellhaven" in clean(self.get(a, "name"))
                suggested = "Inactive" if looks_bh else "Needs Review"
                ev.append("Name looks like a Bellhaven community, so most likely closed or sold: Inactive."
                          if looks_bh else
                          "Name does not look like a Bellhaven community, so it may be filed under the wrong parent "
                          "rather than closed: Needs Review, so someone can find its real owner.")
                if num(self.get(a, "ar")) > 0:
                    ev.append(f"Note: outstanding AR {_money(self.get(a, 'ar'))}; status change does not affect billing records.")
                proposals.append({
                    "key": _key("missing", self.id(a)), "kind": "missing", "account_id": self.id(a),
                    "title": f"Not on website: {self.get(a, 'name')}", "current": self.account_snapshot(a),
                    "changes": {F["status"]: suggested}, "suggested_status": suggested,
                    "rows": [{"field": "status", "current": self.get(a, "status"), "proposed": suggested,
                              "why": "No longer listed by Bellhaven (closed, sold or mislabeled)"}],
                    "note_add": "Not listed on the Bellhaven website as of this review"
                                + ("." if looks_bh else "; may be filed under the wrong parent."), "evidence": ev})
                report.append({"location": "", "result": "In CRM, not on website", "account": self.label(a)})

        # 3. duplicate Bellhaven parent accounts
        for alt in self.alt_parents:
            proposals.append({
                "key": _key("duplicate", self.id(alt), self.parent_id), "kind": "duplicate",
                "account_id": self.id(alt), "title": f"Duplicate parent account: {self.get(alt, 'name')}",
                "current": self.account_snapshot(alt), "other": self.account_snapshot(self.parent),
                "changes": {F["dup"]: self.get(self.parent, "id"), F["status"]: "Inactive"},
                "rows": [{"field": "duplicate_of_account", "current": None, "proposed": self.get(self.parent, "id"),
                          "why": "Second copy of the Bellhaven parent"},
                         {"field": "status", "current": self.get(alt, "status"), "proposed": "Inactive", "why": ""}],
                "note_add": f"Duplicate of Bellhaven parent account {self.parent_id}.",
                "evidence": [f"Name is close to the main parent {self.label(self.parent)}, which has the most "
                             "facilities under it. Its facilities are moved by their own proposals."]})
        return proposals, report
