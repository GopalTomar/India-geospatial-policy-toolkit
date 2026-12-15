"""Access to the signed-in actor for page modules."""
import streamlit as st


def actor():
    return st.session_state.get("_actor")
