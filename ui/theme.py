"""Inject the Apricot Cobalt theme on the signed-in pages (sidebar included)."""
from pathlib import Path

import streamlit as st

HERE = Path(__file__).parent


def inject_theme() -> None:
    css = (HERE / "styles.css").read_text(encoding="utf-8") + "\n" + (HERE / "sidebar.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
