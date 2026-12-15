"""Admin: access approvals, users, usage dashboard, storage/DB gauges, LLM budget,
backups and privacy actions. Every call goes through admin-only services."""
from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from services import admin, authz, backup, states, users
from ui import context


def _gauge(label: str, info: dict) -> None:
    used_mb = info["used_bytes"] / (1024 * 1024)
    limit_mb = info["limit_bytes"] / (1024 * 1024)
    pct = info["share"] * 100
    level = {"ok": "OK", "warning": "WARNING (over 70%)", "alert": "ALERT (over 90%)"}[info["level"]]
    st.progress(min(info["share"], 1.0), text=f"{label}: {used_mb:,.1f} MB of {limit_mb:,.0f} MB "
                                              f"({pct:.1f}%) — {level}")
    if info["level"] == "alert":
        st.error(f"{label} is above 90% of the free-tier limit.")
    elif info["level"] == "warning":
        st.warning(f"{label} is above 70% of the free-tier limit.")


def render():
    actor = context.actor()
    if not authz.allowed(actor, "users.manage"):
        st.error("Administrators only.")
        return
    st.title("Administration")
    tabs = st.tabs(["Access requests", "Users", "Usage", "Capacity & budget", "Backup",
                    "Privacy actions"])
    state_opts = states.available_states()
    state_name = dict(state_opts)

    with tabs[0]:
        reqs = users.pending_requests(actor)
        if not reqs:
            st.info("No pending access requests.")
        for r in reqs:
            with st.container(border=True):
                st.markdown(
                    f"**{r['full_name']}** — {r['designation']}, {r['organisation']}"
                    f"{' · ' + r['department'] if r['department'] else ''}  \n"
                    f"{r['email']} · State/UT: {state_name.get(r['state_code'], 'Takshashila / Other')}"
                    f"  \nRequested role: {users.ROLE_LABELS[r['requested_role']]} · Purpose: "
                    f"{r['purpose']}{(' — ' + r['purpose_other']) if r['purpose_other'] else ''}")
                c1, c2, c3 = st.columns([1.2, 2, 1])
                role = c1.selectbox("Role", list(authz.ROLES),
                                    index=list(authz.ROLES).index(r["requested_role"]),
                                    format_func=users.ROLE_LABELS.get, key=f"role_{r['user_id']}")
                scope = c2.multiselect(
                    "State/UT scope (analyst, reviewer, viewer)", [c for c, _ in state_opts],
                    default=[r["state_code"]] if r["state_code"] else [],
                    format_func=lambda c: state_name.get(c, c), key=f"scope_{r['user_id']}")
                if c3.button("Approve", key=f"ok_{r['user_id']}", type="primary"):
                    try:
                        users.decide(actor, r["user_id"], True, role, scope)
                        st.rerun()
                    except users.ValidationError as exc:
                        st.error(str(exc))
                if c3.button("Reject", key=f"no_{r['user_id']}"):
                    users.decide(actor, r["user_id"], False)
                    st.rerun()

    with tabs[1]:
        for u in users.list_users(actor):
            if u.anonymised_at:
                continue
            c1, c2 = st.columns([4, 1])
            scope = ", ".join(u.scope_states or []) or (u.state_code or "—")
            c1.markdown(f"**{u.full_name}** ({u.email}) — {users.ROLE_LABELS.get(u.role, '—')} · "
                        f"{scope} · status: **{u.status}**")
            if u.id != actor.user_id and u.status in ("approved", "suspended") and u.role:
                new = "suspended" if u.status == "approved" else "approved"
                if c2.button("Suspend" if new == "suspended" else "Reactivate", key=f"st_{u.id}"):
                    users.set_status(actor, u.id, new)
                    st.rerun()

    with tabs[2]:
        c = st.columns(4)
        start = c[0].date_input("From", date.today() - timedelta(days=30))
        end = c[1].date_input("To", date.today())
        state = c[2].selectbox("State/UT", [None] + [s for s, _ in state_opts],
                               format_func=lambda s: "All" if s is None else state_name.get(s, s))
        event = c[3].selectbox("Event", [None] + sorted(admin.telemetry.EVENTS),
                               format_func=lambda e: "All" if e is None else e)
        c2 = st.columns(3)
        role = c2[0].selectbox("Role", [None] + list(authz.ROLES),
                               format_func=lambda r: "All" if r is None else users.ROLE_LABELS[r])
        purpose = c2[1].selectbox("Purpose", [None] + list(users.PURPOSES),
                                  format_func=lambda p: "All" if p is None else p)
        org = c2[2].text_input("Organisation (exact)") or None
        f = admin.EventFilter(start, end, state, org, role, purpose, event)
        summ = admin.summary(actor, f)
        m = st.columns(3)
        m[0].metric("Approved users", sum(summ["users_by_state"].values()))
        m[1].metric("Events in range", sum(summ["events"].values()))
        m[2].metric("Exports in range", sum(summ["exports_per_state"].values()))
        st.markdown("**Users by State/UT**")
        st.dataframe([{"State/UT": state_name.get(k, k), "Users": v}
                      for k, v in summ["users_by_state"].items()], hide_index=True)
        cc = st.columns(3)
        cc[0].markdown("**Active users per week**")
        cc[0].dataframe([{"Week": k, "Users": v} for k, v in summ["active_users_per_week"].items()],
                        hide_index=True)
        cc[1].markdown("**Exports per State/UT**")
        cc[1].dataframe([{"State/UT": k, "Exports": v} for k, v in summ["exports_per_state"].items()],
                        hide_index=True)
        cc[2].markdown("**Purposes (sign-ins)**")
        cc[2].dataframe([{"Purpose": k, "Sign-ins": v} for k, v in summ["purposes"].items()],
                        hide_index=True)
        rows = admin.events(actor, f, limit=500)
        st.markdown(f"**Events** (latest {len(rows)})")
        st.dataframe(rows, hide_index=True)
        st.download_button("Download events (CSV)", admin.events_csv(actor, f),
                           file_name="usage_events.csv", mime="text/csv")

    with tabs[3]:
        _gauge("Database", admin.database_usage(actor))
        _gauge("Evidence file storage", admin.storage_usage(actor))
        b = admin.llm_budget_today(actor)
        if b["enabled"]:
            st.metric("AI polishing requests used today", f"{b['used']} / {b['budget']}",
                      f"{b['remaining']} remaining", delta_color="off")
        else:
            st.info("AI polishing is off (no GROQ_API_KEY). The toolkit uses template text.")

    with tabs[4]:
        lb = admin.last_backup(actor)
        when = lb["last_backup_at"].strftime("%d %b %Y %H:%M UTC") if lb["last_backup_at"] else "never"
        st.markdown(f"**Last backup:** {when}")
        if lb["reminder"]:
            st.warning("No backup in the last 7 days. Download a full backup and store it "
                       "privately (never in the repository or any public place).")
        if st.button("Prepare full backup", type="primary"):
            data, info = backup.build_backup(actor)
            st.session_state["_backup"] = (data, info)
        if st.session_state.get("_backup"):
            data, info = st.session_state["_backup"]
            st.download_button("Download backup ZIP", data, file_name="toolkit_backup.zip",
                               mime="application/zip")
            st.caption(f"SHA-256 {info['sha256']} · {info['size_bytes']:,} bytes")

    with tabs[5]:
        st.markdown("**Delete or anonymise a user's personal data (on request)**")
        candidates = [u for u in users.list_users(actor)
                      if not u.anonymised_at and u.id != actor.user_id]
        pick = st.selectbox("User", candidates, format_func=lambda u: f"{u.full_name} ({u.email})")
        confirm = st.checkbox("I confirm this user asked for their personal data to be deleted.")
        if st.button("Anonymise user", disabled=not (pick and confirm)):
            admin.anonymise_user(actor, pick.id)
            st.success("Personal data removed.")
        st.divider()
        st.markdown("**Purge telemetry older than the retention period**")
        if st.button("Purge old telemetry"):
            st.success(f"Deleted: {admin.purge_telemetry(actor)}")
