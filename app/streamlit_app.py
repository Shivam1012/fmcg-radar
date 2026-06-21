from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path
import streamlit as st

# Ensure sibling package imports work when Streamlit runs this file from app/.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from backend.api import NewsletterRequest, run_newsletter


def _load_streamlit_secrets_into_env() -> None:
    # Streamlit Community Cloud provides secrets via st.secrets; mirror them to env vars used by backend tools.
    try:
        for key, value in st.secrets.items():
            if key.isupper() and isinstance(value, (str, int, float, bool)):
                os.environ[key] = str(value)
    except Exception:
        # No configured secrets or local runtime without secrets.toml.
        return


_load_streamlit_secrets_into_env()


def _render_result(result: dict) -> None:
    errors = result.get("errors", [])
    summary = result.get("summary", "")
    selected_items = result.get("selected_items", [])
    warnings = result.get("warnings", [])
    file_links = result.get("file_links", {})
    run_id = result.get("run_id", "")

    if errors:
        st.error("; ".join(errors))

    if summary:
        st.success(summary)

    if selected_items:
        st.subheader("Selected Deal Items")
        st.dataframe(selected_items, width="stretch")
    else:
        st.info("No qualifying items found for this query.")

    if warnings:
        for warning in warnings:
            st.warning(warning)

    st.subheader("Artifacts")
    for label, path in file_links.items():
        path_obj = Path(path)
        if not path_obj.exists():
            st.warning(f"Missing artifact: {label} ({path})")
            continue

        mime = "application/octet-stream"
        if path_obj.suffix.lower() == ".pdf":
            mime = "application/pdf"
        elif path_obj.suffix.lower() == ".json":
            mime = "application/json"
        elif path_obj.suffix.lower() == ".csv":
            mime = "text/csv"

        with path_obj.open("rb") as f:
            st.download_button(
                label=f"Download {label}",
                data=f.read(),
                file_name=path_obj.name,
                mime=mime,
                key=f"download-{run_id}-{label}",
            )

    st.caption(f"Run ID: {run_id}")



st.set_page_config(page_title="FMCG Radar", page_icon="news", layout="wide")

st.title("FMCG Radar")
st.caption("Websearch/RSS feed powered FMCG M&A and investment intelligence newsletter in PDF + CSV")

if "latest_result" not in st.session_state:
    st.session_state["latest_result"] = None

with st.form("newsletter_form"):
    query = st.text_input("Query", value="Latest FMCG M&A and investment deals")
    col1, col2 = st.columns(2)
    with col1:
        date_from = st.date_input("From", value=date.today() - timedelta(days=7))
    with col2:
        date_to = st.date_input("To", value=date.today())
    regions_text = st.text_input("Regions (comma separated, optional)", value="")
    max_items = st.slider("Max items to fetch", min_value=5, max_value=100, value=30)
    submitted = st.form_submit_button("Generate Newsletter")

if submitted:
    if not query.strip():
        st.error("Query is required.")
    else:
        with st.spinner("Running agent pipeline..."):
            regions = [r.strip() for r in regions_text.split(",") if r.strip()]
            payload = NewsletterRequest(
                query=query,
                date_from=date_from.isoformat(),
                date_to=date_to.isoformat(),
                regions=regions,
                max_items=max_items,
            )
            result = run_newsletter(payload)
        st.session_state["latest_result"] = result.model_dump()

if st.session_state.get("latest_result"):
    _render_result(st.session_state["latest_result"])
