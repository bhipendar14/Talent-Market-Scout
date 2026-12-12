"""Streamlit interface for the Talent Market Scout agent."""

from __future__ import annotations

from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command

from src.formatter import brief_to_json, brief_to_markdown
from src.graph import graph
from src.state import MarketBrief, UserPreferences
from src.tools import COUNTRY_CODES

load_dotenv()

st.set_page_config(page_title="Talent Market Scout", page_icon="🧭", layout="wide")
st.title("🧭 Talent Market Scout")
st.caption("Explore live job listings and evidence-led talent-market signals.")


def _render_brief(brief) -> None:
    st.markdown(brief_to_markdown(brief))
    left, right = st.columns(2)
    left.download_button(
        "Download Markdown",
        brief_to_markdown(brief),
        file_name="talent_market_brief.md",
        mime="text/markdown",
    )
    right.download_button(
        "Download JSON",
        brief_to_json(brief),
        file_name="talent_market_brief.json",
        mime="application/json",
    )


if "scout_config" not in st.session_state:
    with st.form("scout_preferences_form"):
        query = st.text_input("Role or skills", placeholder="e.g. data analyst")
        country = st.selectbox(
            "Country",
            options=sorted(COUNTRY_CODES),
            format_func=lambda code: f"{COUNTRY_CODES[code]} ({code})",
            index=sorted(COUNTRY_CODES).index("gb"),
        )
        location = st.text_input("City or region (optional)")
        count = st.slider("Maximum listings", min_value=1, max_value=50, value=30)
        remote_only = st.checkbox("Remote-only search")
        experience = st.text_input("Experience level (optional)")
        job_type = st.text_input("Job type (optional)")
        submitted = st.form_submit_button("Review search")

    if submitted:
        preferences = UserPreferences(
            query=query,
            country=country,
            location=location or None,
            results_per_page=count,
            remote_only=remote_only,
            experience_level=experience or None,
            job_type=job_type or None,
        )
        config = {"configurable": {"thread_id": str(uuid4())}}
        result = graph.invoke(
            {"preferences": preferences.model_dump(mode="json")},
            config=config,
        )
        if result.get("__interrupt__"):
            st.session_state["scout_config"] = config
            st.session_state["scout_pending_preferences"] = preferences.model_dump(mode="json")
            st.rerun()
        elif result.get("status") == "complete":
            st.session_state["scout_brief"] = MarketBrief.model_validate(result["brief"])
            st.rerun()

if "scout_config" in st.session_state:
    st.subheader("Confirm your search")
    st.json(st.session_state["scout_pending_preferences"])
    st.info("Approving will call Adzuna and send short listing excerpts to Groq for analysis.")
    approve_col, cancel_col = st.columns(2)
    if approve_col.button("Approve and search", type="primary"):
        result = graph.invoke(
            Command(resume={"approved": True}),
            config=st.session_state["scout_config"],
        )
        del st.session_state["scout_config"]
        del st.session_state["scout_pending_preferences"]
        if result.get("status") == "complete":
            st.session_state["scout_brief"] = MarketBrief.model_validate(result["brief"])
        st.rerun()
    if cancel_col.button("Cancel"):
        graph.invoke(
            Command(resume={"approved": False}),
            config=st.session_state["scout_config"],
        )
        del st.session_state["scout_config"]
        del st.session_state["scout_pending_preferences"]
        st.rerun()

if "scout_brief" in st.session_state:
    _render_brief(st.session_state["scout_brief"])
