"""Step 3: the review app. Start it with:  streamlit run review_app.py
Nothing is written to the CRM until you click Approve."""
import json

import pandas as pd
import streamlit as st

import store
from applier import apply_proposal
from crm_client import CRM
from matcher import KIND_LABELS

st.set_page_config(page_title="Bellhaven CRM review", layout="wide")


@st.cache_resource
def get_crm():
    return CRM()


conn = store.connect()
st.title("Bellhaven CRM review")
st.write("Each card is one proposed change. Check the evidence, then approve or reject. "
         "Approving writes the change to the CRM right away.")

todo, done = st.tabs(["To review", "Decided"])

with todo:
    rows = store.open_items(conn)
    if not rows:
        st.info("Nothing to review. Run `python run_pipeline.py` to look for new changes.")
    kinds = sorted({r["kind"] for r in rows})
    chosen = st.multiselect("Show", kinds, default=kinds, format_func=lambda k: KIND_LABELS.get(k, k))
    st.caption(f"{sum(1 for r in rows if r['kind'] in chosen)} waiting")

    for r in rows:
        if r["kind"] not in chosen:
            continue
        p = json.loads(r["data"])
        with st.container(border=True):
            st.subheader(p["title"])
            st.caption(f"{KIND_LABELS.get(p['kind'], p['kind'])}"
                       + (f" · account {p['account_id']}" if p.get("account_id") else ""))
            if r["status"] == "failed":
                st.error(f"Last attempt failed: {r['result']}")

            if p.get("rows"):
                st.markdown("**Proposed change**")
                st.dataframe(pd.DataFrame(p["rows"]).astype(str), hide_index=True)
            if p.get("payload"):
                st.markdown("**New account to create**")
                st.dataframe(pd.DataFrame([p["payload"]]).astype(str), hide_index=True)

            st.markdown("**Evidence**")
            for line in p.get("evidence", []):
                st.markdown(f"- {line}")
            cols = st.columns(2)
            if p.get("location"):
                cols[0].markdown("**Website says**")
                cols[0].json(p["location"], expanded=False)
            if p.get("current"):
                cols[1].markdown("**CRM says now**")
                cols[1].json(p["current"], expanded=False)
            if p.get("other"):
                cols[1].markdown("**Surviving account**")
                cols[1].json(p["other"], expanded=False)

            choice = None
            if p["kind"] == "missing":
                options = ["Inactive", "Needs Review"]
                choice = st.radio("Set status to", options, horizontal=True, key="s" + r["key"],
                                  index=options.index(p.get("suggested_status", "Inactive")))
            comment = st.text_input("Comment (optional)", key="c" + r["key"])
            a, b, _ = st.columns([1, 1, 4])
            if a.button("Approve", key="a" + r["key"], type="primary"):
                try:
                    result = apply_proposal(get_crm(), p, p.get("note_field"), choice,
                                            save=lambda d, k=r["key"]: store.save_data(conn, k, d))
                    store.set_status(conn, r["key"], "applied", result, comment)
                    st.toast(f"Approved. {result}")
                except Exception as e:
                    store.set_status(conn, r["key"], "failed", str(e), comment)
                st.rerun()
            if b.button("Reject", key="r" + r["key"]):
                store.set_status(conn, r["key"], "rejected", "Not written to CRM", comment)
                st.toast("Rejected. It won't be proposed again.")
                st.rerun()

with done:
    rows = store.decided_items(conn)
    if rows:
        st.dataframe(pd.DataFrame([{"decided": r["decided_at"], "decision": r["status"], "title": r["title"],
                                    "result": r["result"], "comment": r["comment"]} for r in rows]),
                     hide_index=True)
    else:
        st.info("No decisions yet.")
