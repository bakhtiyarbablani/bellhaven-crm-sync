"""Talks to the CRM API. Every request carries your token."""
import re
import time
import requests
from config import API_BASE, OPENAPI_URL, get_token

# Possible names for each field. The first one that exists in your CRM is used.
FIELD_CANDIDATES = {
    "id": ["id", "account_id"],
    "name": ["name", "account_name"],
    "street": ["billing_street", "address", "street", "address_line1", "address_line_1", "address1", "street_address"],
    "city": ["billing_city", "city"],
    "state": ["billing_state", "state", "state_code"],
    "zip": ["billing_zip", "zip", "zip_code", "postal_code", "zipcode", "postcode"],
    "care": ["care_type", "care_offerings", "care_types", "care_levels", "levels_of_care", "services", "offerings",
             "care_services"],
    "parent": ["parent_id", "parent_account_id"],
    "status": ["status"],
    "note": ["note", "notes"],
    "dup": ["duplicate_of_account", "duplicate_of_account_id"],
    "chow": ["chow_current_account", "chow_current_account_id"],
    "revenue": ["lifetime_revenue"],
    "ar": ["outstanding_ar"],
}


def detect_fields(accounts):
    keys = set()
    for a in accounts:
        keys |= set(a.keys())
    return {logical: next((c for c in cands if c in keys), None)
            for logical, cands in FIELD_CANDIDATES.items()}


def _items(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("items", "results", "data", "accounts", "records"):
            if isinstance(data.get(k), list):
                return data[k]
        for v in data.values():
            if isinstance(v, list):
                return v
    return []


def _unwrap(data):
    """API may return the account itself, or wrap it like {"account": {...}}."""
    if isinstance(data, dict) and "id" not in data and "account_id" not in data:
        for v in data.values():
            if isinstance(v, dict) and ("id" in v or "account_id" in v):
                return v
    return data


class CRM:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {get_token()}",
                                     "Accept": "application/json"})
        self.update_method = "PATCH"
        self.spec = None
        self._discover()

    def _discover(self):
        try:
            self.spec = self.session.get(OPENAPI_URL, timeout=30).json()
        except Exception:
            return
        for path, ops in (self.spec.get("paths") or {}).items():
            if re.search(r"/accounts/\{[^}]+\}$", path):
                if "patch" in ops:
                    self.update_method = "PATCH"
                elif "put" in ops:
                    self.update_method = "PUT"

    def _request(self, method, path, **kw):
        for attempt in range(5):
            r = self.session.request(method, API_BASE + path, timeout=30, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"{method} {path} failed with {r.status_code}: {r.text[:600]}")
            return r.json() if r.content else None
        raise RuntimeError(f"{method} {path} kept failing; try again later.")

    def list_accounts(self, page_size=50):
        accounts, page = [], 1
        while page <= 200:
            data = self._request("GET", "/accounts", params={"page": page, "page_size": page_size})
            items = _items(data)
            accounts.extend(items)
            total = data.get("total") if isinstance(data, dict) else None
            if not items or len(items) < page_size or (total and len(accounts) >= total):
                break
            page += 1
        unique = {}
        for a in accounts:
            unique[str(a.get("account_id", a.get("id")))] = a
        return list(unique.values())

    def get_account(self, account_id):
        return _unwrap(self._request("GET", f"/accounts/{account_id}"))

    def create_account(self, payload):
        return _unwrap(self._request("POST", "/accounts", json=payload))

    def update_account(self, account_id, changes):
        if self.update_method == "PUT":
            current = self.get_account(account_id)
            current.update(changes)
            return _unwrap(self._request("PUT", f"/accounts/{account_id}", json=current))
        return _unwrap(self._request("PATCH", f"/accounts/{account_id}", json=changes))
