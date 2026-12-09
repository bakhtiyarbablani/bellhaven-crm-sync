"""Writes ONE approved proposal to the CRM. Only the review app calls this."""
from datetime import date


def _with_note(crm, account_id, note_field, note_add, changes):
    if not note_field or not note_add:
        return changes
    current = crm.get_account(account_id) or {}
    existing = (current.get(note_field) or "").strip()
    line = f"[{date.today().isoformat()} Bellhaven website sync] {note_add}"
    changes = dict(changes)
    changes[note_field] = f"{existing}\n{line}" if existing else line
    return changes


def apply_proposal(crm, p, note_field, status_choice=None, save=None):
    kind = p["kind"]
    if kind == "create":
        acct = crm.create_account(p["payload"])
        return f"Created account {acct.get('account_id') or acct.get('id')}"

    if kind == "chow":
        new_id = p.get("created_id")
        if not new_id:  # create only once, even if the next step fails and we retry
            acct = crm.create_account(p["payload"])
            new_id = acct.get("account_id") or acct.get("id")
            if not new_id:
                raise RuntimeError(f"Account was created but no id came back: {acct}")
            p["created_id"] = new_id
            if save:
                save(p)
        crm.update_account(p["account_id"], {p["chow_field"]: new_id})
        return f"Created account {new_id}; old account {p['account_id']} left as is, chow_current_account = {new_id}"

    changes = dict(p["changes"])
    if kind == "missing" and status_choice:
        changes = {k: (status_choice if v in ("Inactive", "Needs Review") else v) for k, v in changes.items()}
    changes = _with_note(crm, p["account_id"], note_field, p.get("note_add"), changes)
    crm.update_account(p["account_id"], changes)
    return f"Updated account {p['account_id']}: " + ", ".join(k for k in changes)
