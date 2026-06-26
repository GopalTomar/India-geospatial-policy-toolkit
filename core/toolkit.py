"""
Shared toolkit layer for the State Geospatial Policy Toolkit.

Provides:
  * inject_theme()      — institutional (Takshashila-style) CSS
  * workflow state       — selected State/UT + per-step completion, in session_state
  * UI components        — tool_intro, next_action, summary_panel, action_card,
                           progress, status_pill, sidebar_nav

Everything is grounded in real artifacts (DB assessments, session outputs); no
state facts or scores are invented here.
"""
import streamlit as st

import config

# ---------------------------------------------------------------------------
# Workflow definition (the 8 guided steps -> the tool page that fulfils each)
# ---------------------------------------------------------------------------
STEPS = [
    ("select", "Select State/UT", "india_map"),
    ("context", "Build State Context", "state_explorer"),
    ("readiness", "Readiness Assessment", "readiness"),
    ("gaps", "Review Gaps", "gap_analysis"),
    ("roadmap", "Generate Roadmap", "roadmap_generator"),
    ("draft", "Draft Policy", "policy_generator"),
    ("compliance", "Check Compliance", "legal_compliance"),
    ("export", "Export Toolkit Package", "exporter"),
]
STEP_KEYS = [s[0] for s in STEPS]
STEP_LABELS = {s[0]: s[1] for s in STEPS}
STEP_PAGE = {s[0]: s[2] for s in STEPS}

PRIMARY = "#8C1D2C"   # deep maroon
ACCENT = "#D9822B"    # muted orange


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------
def active_state():
    return st.session_state.get("active_state_name")


def set_active_state(name):
    if name and name != st.session_state.get("active_state_name"):
        st.session_state["active_state_name"] = name
        mark_done("select", name)


def active_code():
    name = active_state()
    if not name:
        return None
    from core import data_loader
    r = data_loader.get_state(name)
    return r["state_code"] if r else None


def nav_to(page_key):
    st.session_state["_nav"] = page_key
    st.rerun()


def _done_set(step):
    return st.session_state.setdefault(f"_done_{step}", set())


def mark_done(step, name=None):
    name = name or active_state()
    if name:
        _done_set(step).add(name)


def is_done(step, name=None):
    name = name or active_state()
    if not name:
        return False
    # Derive completion from real artifacts where possible.
    if step == "select":
        return bool(name)
    if step == "readiness":
        from core import db, data_loader
        r = data_loader.get_state(name)
        return bool(r and db.latest_assessment(r["state_code"]))
    if step == "roadmap":
        rm = st.session_state.get("last_roadmap")
        return bool(rm and rm.get("state") == name)
    if step == "draft":
        p = st.session_state.get("last_policy")
        return bool(p and p.get("state_name") == name)
    if step == "compliance":
        c = st.session_state.get("last_compliance")
        return bool(c and c.get("state") == name)
    if step == "export":
        pk = st.session_state.get("last_package")
        return bool(pk and pk.get("state_name") == name)
    return name in _done_set(step)


def status_label(step):
    """Not started / In progress / Completed for the active state."""
    if not active_state():
        return "Not started"
    if is_done(step):
        return "Completed"
    # In progress if a prior step is done but this one isn't.
    i = STEP_KEYS.index(step)
    if i == 0:
        return "In progress" if active_state() else "Not started"
    return "In progress" if is_done(STEP_KEYS[i - 1]) else "Not started"


def current_step():
    """Index of the first not-completed step (0-based)."""
    for i, k in enumerate(STEP_KEYS):
        if not is_done(k):
            return i
    return len(STEP_KEYS) - 1


# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------
def inject_theme():
    st.markdown(
        f"""
        <style>
        :root {{ --tk-primary:{PRIMARY}; --tk-accent:{ACCENT}; }}
        .stApp {{ background:#FFFFFF; }}
        h1, h2, h3 {{ color:{PRIMARY}; font-weight:700; letter-spacing:-0.01em; }}
        h1 {{ border-bottom:3px solid {ACCENT}; padding-bottom:.25rem; }}
        /* Bordered containers -> clean cards */
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            background:#FFFFFF; border:1px solid #ECE5DA !important;
            border-radius:12px; box-shadow:0 1px 4px rgba(60,30,20,.06);
        }}
        /* Buttons */
        .stButton > button, .stDownloadButton > button {{
            border-radius:8px; font-weight:600; border:1px solid {PRIMARY};
        }}
        .stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] {{
            background:{PRIMARY}; border-color:{PRIMARY};
        }}
        .stButton > button[kind="secondary"] {{ color:{PRIMARY}; background:#FFFFFF; }}
        /* Sidebar */
        section[data-testid="stSidebar"] {{ background:#F6F2EC; }}
        section[data-testid="stSidebar"] .stButton > button {{
            width:100%; text-align:left; border:1px solid transparent;
            background:transparent; color:#1F2024; font-weight:500; padding:.35rem .6rem;
        }}
        section[data-testid="stSidebar"] .stButton > button:hover {{
            background:#EFE7DA; border-color:#E4D8C7;
        }}
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
            background:{PRIMARY}; color:#FFFFFF; border-color:{PRIMARY};
        }}
        .tk-section {{ color:{PRIMARY}; font-size:.72rem; font-weight:800;
            letter-spacing:.08em; margin:.9rem 0 .15rem .2rem; text-transform:uppercase; }}
        .tk-pill {{ display:inline-block; padding:.08rem .5rem; border-radius:999px;
            font-size:.72rem; font-weight:700; }}
        .tk-pill.ns {{ background:#ECECEC; color:#666; }}
        .tk-pill.ip {{ background:#FBE7CF; color:#9A5B12; }}
        .tk-pill.done {{ background:#DDF0E0; color:#1F7A3D; }}
        .tk-intro {{ background:#FBF8F3; border-left:4px solid {ACCENT};
            border-radius:8px; padding:.8rem 1rem; margin:.2rem 0 1rem; }}
        .tk-next {{ background:#FFF4E8; border:1px solid #F2D6B3; border-radius:10px;
            padding:.7rem .9rem; margin-top:.4rem; }}
        .tk-kicker {{ color:{ACCENT}; font-weight:800; font-size:.75rem;
            letter-spacing:.06em; text-transform:uppercase; }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Reusable tool UI
# ---------------------------------------------------------------------------
def _pill(label):
    cls = {"Not started": "ns", "In progress": "ip", "Completed": "done"}[label]
    return f'<span class="tk-pill {cls}">{label}</span>'


def tool_intro(title, helps, inputs, outputs, step=None):
    """Standard tool header: title + what it does + required inputs + outputs."""
    st.title(title)
    if step is not None:
        i = STEP_KEYS.index(step) if step in STEP_KEYS else None
        if i is not None:
            st.markdown(
                f'<div class="tk-kicker">Step {i + 1} of {len(STEPS)} · '
                f'{STEP_LABELS[step]}</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="tk-intro"><b>What this tool helps you do:</b> {helps}<br>'
        f'<b>Required input:</b> {inputs}<br>'
        f'<b>You will get:</b> {outputs}</div>',
        unsafe_allow_html=True)


def next_action(message, page_key, button_label):
    """'Next recommended action' block with a navigation button."""
    st.markdown(f'<div class="tk-next"><b>Next recommended action:</b> {message}</div>',
                unsafe_allow_html=True)
    if st.button(f"➡️ {button_label}", key=f"next_{page_key}_{button_label}", type="primary"):
        nav_to(page_key)


def require_state():
    """Guard: ensure a State/UT is selected; offer a picker if not."""
    from core import data_loader
    name = active_state()
    if name:
        return name
    st.warning("No State/UT selected yet. Pick one to use this tool.")
    pick = st.selectbox("Select State/UT", data_loader.state_names(), key="require_pick")
    if st.button("Use this State/UT", type="primary"):
        set_active_state(pick)
        st.rerun()
    return None


def action_card(title, what, need, give, button_label, page_key):
    """Homepage action card."""
    with st.container(border=True):
        st.markdown(f"#### {title}")
        st.markdown(f"<span class='tk-kicker'>What it does</span><br>{what}",
                    unsafe_allow_html=True)
        st.markdown(f"<span class='tk-kicker'>You provide</span><br>{need}",
                    unsafe_allow_html=True)
        st.markdown(f"<span class='tk-kicker'>You get</span><br>{give}",
                    unsafe_allow_html=True)
        if st.button(button_label, key=f"card_{page_key}", type="primary",
                     use_container_width=True):
            nav_to(page_key)


def progress(step_key):
    """Visible progress indicator + bar for a workflow step."""
    if step_key not in STEP_KEYS:
        return
    i = STEP_KEYS.index(step_key)
    st.progress((i + 1) / len(STEPS),
                text=f"Step {i + 1} of {len(STEPS)}: {STEP_LABELS[step_key]}")


def summary_panel(location=None):
    """Toolkit status panel (active state + workflow statuses)."""
    target = location or st.sidebar
    name = active_state() or "— none —"
    target.markdown('<div class="tk-section">Toolkit status</div>', unsafe_allow_html=True)
    target.markdown(f"**Active State/UT:** {name}")
    cs = current_step()
    target.markdown(f"**Current step:** {cs + 1} of {len(STEPS)} · {STEP_LABELS[STEP_KEYS[cs]]}")
    rows = [
        ("Readiness", status_label("readiness")),
        ("Roadmap", status_label("roadmap")),
        ("Policy draft", status_label("draft")),
        ("Compliance", status_label("compliance")),
        ("Export package", status_label("export")),
    ]
    html = "".join(f"<div style='margin:.15rem 0'>{lbl}: {_pill(stt)}</div>"
                   for lbl, stt in rows)
    target.markdown(html, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Sidebar workflow navigation
# ---------------------------------------------------------------------------
NAV_SECTIONS = [
    ("Start", [("🧭 Toolkit Home", "home"), ("▶️ Guided Workflow", "workflow")]),
    ("Step 1 · Context", [
        ("State Context Builder", "state_explorer"),
        ("India Map / State Selector", "india_map"),
        ("Framework Q&A Assistant", "copilot")]),
    ("Step 2 · Diagnose", [
        ("Readiness Assessment Tool", "readiness"),
        ("Legal Compliance Checker", "legal_compliance"),
        ("Gap Analysis Summary", "gap_analysis")]),
    ("Step 3 · Plan", [
        ("Roadmap Generator", "roadmap_generator"),
        ("Best Practices Reference", "best_practices"),
        ("Citizen Impact Planner", "citizen_impact"),
        ("Entrepreneurship Explorer", "entrepreneurship")]),
    ("Step 4 · Draft", [
        ("Policy Drafting Tool", "policy_generator"),
        ("Policy Copilot", "copilot")]),
    ("Step 5 · Compare & Export", [
        ("State Benchmarking Tool", "comparison"),
        ("Policy Package Exporter", "exporter")]),
]


def sidebar_nav(active_page):
    st.sidebar.markdown(f"### 🛰️ State Geospatial<br>Policy Toolkit", unsafe_allow_html=True)
    st.sidebar.caption("A practical toolkit for Indian States & UTs")
    for section, items in NAV_SECTIONS:
        st.sidebar.markdown(f'<div class="tk-section">{section}</div>', unsafe_allow_html=True)
        for label, key in items:
            is_active = (key == active_page)
            if st.sidebar.button(label, key=f"nav_{key}_{label}",
                                 type="primary" if is_active else "secondary"):
                if not is_active:
                    nav_to(key)
    st.sidebar.divider()
    summary_panel()


def ai_settings_panel(location=None):
    """Let each user supply their OWN Groq API key (session-only, never saved to disk).
    The whole toolkit works without a key; a key only enables AI prose synthesis."""
    from core import llm
    target = location or st.sidebar
    source = llm.key_source()
    icon = {"session": "🟢", "server": "🟢", "none": "⚪"}[source]
    label = {"session": "AI on (your key)",
             "server": "AI on (server key)",
             "none": "AI off (offline mode)"}[source]
    with target.expander(f"{icon} AI settings — {label}", expanded=(source == "none")):
        st.caption("Bring your own Groq API key to enable AI-assisted policy drafting "
                   "and the Q&A copilot. The toolkit works fully without it — every "
                   "feature falls back to framework-only output.")
        key = st.text_input("Groq API key", type="password",
                            value=st.session_state.get("groq_api_key", ""),
                            placeholder="gsk_…", key="groq_api_key_input")
        model = st.text_input("Model (optional)",
                              value=st.session_state.get("groq_model", ""),
                              placeholder=config.GROQ_MODEL, key="groq_model_input")
        c1, c2 = st.columns(2)
        if c1.button("Save & test", key="ai_save_test", type="primary"):
            st.session_state["groq_api_key"] = key.strip()
            st.session_state["groq_model"] = model.strip()
            ok, msg = llm.ping()
            (st.success if ok else st.warning)(msg)
        if c2.button("Clear key", key="ai_clear"):
            st.session_state.pop("groq_api_key", None)
            st.session_state.pop("groq_model", None)
            st.session_state.pop("groq_api_key_input", None)
            st.session_state.pop("groq_model_input", None)
            st.rerun()
        st.caption("🔒 Your key is kept only for this browser session and is never "
                   "written to disk or shared. Get a free key at console.groq.com/keys.")