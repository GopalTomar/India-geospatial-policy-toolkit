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


_FLASH = "_admin_flash"
_ROLES = list(users.ROLE_LABELS)  # admin, analyst, state_representative, reviewer, viewer


def _when(ts) -> str:
    return ts.strftime("%d %b %Y %H:%M UTC") if ts else "—"


def _flash(kind: str, text: str) -> None:
    st.session_state[_FLASH] = (kind, text)


def _show_flash() -> None:
    msg = st.session_state.pop(_FLASH, None)
    if msg:
        getattr(st, msg[0])(msg[1])


def _run(action, success: str) -> None:
    """Run an admin service call; report the outcome on the next run."""
    try:
        action()
    except (users.ValidationError, authz.PermissionDenied) as exc:
        st.error(str(exc))
        return
    _flash("success", success)
    st.rerun()


def _access_text(row: dict, state_name: dict) -> str:
    if row["role"] == "admin":
        return "All States/UTs"
    if row["role"] == "state_representative":
        return state_name.get(row["state_code"], row["state_code"] or "—")
    if row["role"] in users.LIST_SCOPED_ROLES:
        return ", ".join(state_name.get(c, c) for c in row["scope_states"]) or "—"
    home = state_name.get(row["state_code"]) if row["state_code"] else None
    return f"(requested: {home})" if home else "—"


def _status_text(status: str) -> str:
    mark = {"approved": "✓", "pending": "…", "suspended": "⏸", "rejected": "✕"}.get(status, "?")
    return f"{mark} {users.STATUS_LABELS.get(status, status)}"


def _scope_inputs(prefix: str, role: str, row: dict, state_opts, state_name) -> dict:
    """Inputs for the State/UT access a role needs; returns kwargs for the service."""
    codes = [c for c, _ in state_opts]
    if role == "state_representative":
        current = row["state_code"] if row["state_code"] in codes else None
        code = st.selectbox("State/UT (exactly one)", codes,
                            index=codes.index(current) if current else None,
                            format_func=lambda c: state_name.get(c, c),
                            placeholder="Choose a State/UT", key=f"{prefix}_rep")
        return {"state_code": code}
    if role in users.LIST_SCOPED_ROLES:
        default = [c for c in (row["scope_states"] or
                               ([row["state_code"]] if row["state_code"] else []))
                   if c in codes]
        picked = st.multiselect("States/UTs (one or more)", codes, default=default,
                                format_func=lambda c: state_name.get(c, c),
                                key=f"{prefix}_list")
        return {"scope_states": picked}
    st.caption("Administrators have access to all States/UTs.")
    return {}


def _role_panel(actor, row, state_opts, state_name) -> None:
    uid = row["user_id"]
    if uid == actor.user_id:
        st.info("You cannot change your own role. Ask another administrator.")
        return
    if row["status"] not in ("approved", "suspended"):
        st.info("Decide the access request first (Account status).")
        return
    current = row["role"] if row["role"] in _ROLES else None
    new_role = st.selectbox("New role", _ROLES,
                            index=_ROLES.index(current) if current else 0,
                            format_func=users.ROLE_LABELS.get, key=f"role_new_{uid}")
    kwargs = {}
    if new_role != current:
        kwargs = _scope_inputs(f"role_scope_{uid}", new_role, row, state_opts, state_name)
    reason = st.text_input("Reason (recorded in the audit log; no personal data)",
                           max_chars=users.REASON_MAX, key=f"role_reason_{uid}")
    ok = False
    if new_role == current:
        st.caption("Choose a different role to change it.")
    else:
        if new_role == "admin":
            st.warning("Administrators can manage every account and see all usage data.")
        ok = st.checkbox(f"Confirm: change role from {users.ROLE_LABELS.get(current, '—')} "
                         f"to {users.ROLE_LABELS[new_role]}", key=f"role_ok_{uid}")
    if st.button("Edit role", type="primary", disabled=not ok, key=f"role_btn_{uid}"):
        _run(lambda: users.change_role(actor, uid, new_role, reason, **kwargs),
             f"Role changed to {users.ROLE_LABELS[new_role]} for {row['full_name']}. "
             "It applies at their next page load.")


def _scope_panel(actor, row, state_opts, state_name) -> None:
    uid = row["user_id"]
    if row["role"] == "admin":
        st.info("Administrators have access to all States/UTs.")
        return
    if row["role"] not in _ROLES:
        st.info("Decide the access request first (Account status).")
        return
    st.markdown(f"Current access: **{_access_text(row, state_name)}**")
    kwargs = _scope_inputs(f"scope_{uid}", row["role"], row, state_opts, state_name)
    reason = st.text_input("Reason (recorded in the audit log; no personal data)",
                           max_chars=users.REASON_MAX, key=f"scope_reason_{uid}")
    ok = st.checkbox("Confirm the new State/UT access", key=f"scope_ok_{uid}")
    if st.button("Update permissions", type="primary", disabled=not ok, key=f"scope_btn_{uid}"):
        _run(lambda: users.set_state_access(actor, uid, reason=reason, **kwargs),
             f"State/UT access updated for {row['full_name']}.")


def _status_panel(actor, row, state_opts, state_name) -> None:
    uid, status, name = row["user_id"], row["status"], row["full_name"]
    st.markdown(f"Current status: **{_status_text(status)}**")
    if uid == actor.user_id:
        st.info("You cannot change your own account status.")
        return
    if status == "approved":
        st.markdown("Suspending blocks access at the user's next page load. Their role, "
                    "State/UT access and work are kept, so the account can be reactivated.")
        reason = st.text_input("Reason for suspension (recorded in the audit log)",
                               max_chars=users.REASON_MAX, key=f"sus_reason_{uid}")
        ok = st.checkbox(f"Confirm: suspend {name}", key=f"sus_ok_{uid}")
        if st.button("Suspend", disabled=not ok, key=f"sus_btn_{uid}"):
            _run(lambda: users.suspend(actor, uid, reason), f"{name} is suspended.")
    elif status == "suspended":
        st.markdown(f"Reactivating restores access as **{users.ROLE_LABELS.get(row['role'], '—')}"
                    f"** for **{_access_text(row, state_name)}**. The user signs in again with "
                    "the same email; no new registration is needed.")
        reason = st.text_input("Reason (optional)", max_chars=users.REASON_MAX,
                               key=f"react_reason_{uid}")
        ok = st.checkbox(f"Confirm: reactivate {name}", key=f"react_ok_{uid}")
        if st.button("Reactivate", type="primary", disabled=not ok, key=f"react_btn_{uid}"):
            _run(lambda: users.reactivate(actor, uid, reason), f"{name} is reactivated.")
    elif status in ("pending", "rejected"):
        _decision_controls(actor, row, state_opts, state_name, f"um_{uid}")


def _decision_controls(actor, row, state_opts, state_name, prefix) -> None:
    uid, name = row["user_id"], row["full_name"]
    requested = row.get("requested_role")
    role = st.selectbox("Role to grant", _ROLES,
                        index=_ROLES.index(requested) if requested in _ROLES else 0,
                        format_func=users.ROLE_LABELS.get, key=f"{prefix}_role")
    kwargs = _scope_inputs(f"{prefix}_scope", role, row, state_opts, state_name)
    note = st.text_input("Note (optional, recorded in the audit log)",
                         max_chars=users.REASON_MAX, key=f"{prefix}_note")
    c1, c2 = st.columns(2)
    if c1.button("Approve", type="primary", key=f"{prefix}_ok"):
        def approve():
            if role == "state_representative" and kwargs.get("state_code") \
                    and kwargs["state_code"] != row["state_code"]:
                raise users.ValidationError("A State representative is approved for the "
                                            "State/UT they registered with; change it after "
                                            "approval with Update permissions.")
            users.decide(actor, uid, True, role, kwargs.get("scope_states"), note)
        _run(approve, f"{name} is approved as {users.ROLE_LABELS[role]}.")
    if row["status"] == "pending":
        ok = c2.checkbox("Confirm rejection", key=f"{prefix}_rej_ok")
        if c2.button("Reject", disabled=not ok, key=f"{prefix}_rej"):
            _run(lambda: users.decide(actor, uid, False, note=note),
                 f"{name}'s request was rejected.")


def _details(row, state_name) -> None:
    st.markdown(
        f"- **Email:** {row['email'] or '—'}\n"
        f"- **Designation / organisation:** {row['designation'] or '—'}, "
        f"{row['organisation'] or '—'}"
        f"{(' · ' + row['department']) if row['department'] else ''}\n"
        f"- **Registered State/UT:** {state_name.get(row['state_code'], 'Takshashila / Other')}\n"
        f"- **Requested role:** {users.ROLE_LABELS.get(row['requested_role'], '—')}\n"
        f"- **Purpose:** {row['purpose'] or '—'}\n"
        f"- **Registered:** {_when(row['created_at'])} · **Approved:** {_when(row['approved_at'])}"
        f" · **Last sign-in:** {_when(row['last_login'])}\n"
        f"- **User id:** `{row['user_id']}`")


def _user_management(actor, state_opts, state_name) -> None:
    everyone = users.user_directory(actor)
    counts = {k: sum(1 for r in everyone if r["status"] == k) for k in users.STATUSES}
    m = st.columns(4)
    for col, key in zip(m, ("approved", "pending", "suspended", "rejected"), strict=True):
        col.metric(users.STATUS_LABELS[key], counts[key])

    f = st.columns([2, 1, 1, 1.4])
    search = f[0].text_input("Search name or email", key="um_search")
    role = f[1].selectbox("Role", [None, *_ROLES], key="um_role",
                          format_func=lambda r: "All roles" if r is None else users.ROLE_LABELS[r])
    status = f[2].selectbox("Status", [None, *users.STATUSES], key="um_status",
                            format_func=lambda x: "All statuses" if x is None
                            else users.STATUS_LABELS[x])
    state = f[3].selectbox("State/UT", [None] + [c for c, _ in state_opts], key="um_state",
                           format_func=lambda c: "All States/UTs" if c is None
                           else state_name.get(c, c))
    rows = users.user_directory(actor, search, role, status, state)
    if not rows:
        st.info("No accounts match these filters.")
        return
    st.dataframe([{"Name": r["full_name"], "Email": r["email"],
                   "Role": users.ROLE_LABELS.get(r["role"], "—"),
                   "Status": _status_text(r["status"]),
                   "State/UT access": _access_text(r, state_name),
                   "Registered": _when(r["created_at"]),
                   "Last sign-in": _when(r["last_login"])} for r in rows],
                 hide_index=True, width="stretch")

    by_id = {r["user_id"]: r for r in rows}
    pick = st.selectbox("Select an account to manage", list(by_id), index=None,
                        placeholder="Choose a user",
                        format_func=lambda i: f"{by_id[i]['full_name']} ({by_id[i]['email']})"
                        f" — {users.STATUS_LABELS.get(by_id[i]['status'], '')}",
                        key="um_pick")
    if pick is None:
        return
    row = by_id[pick]
    with st.container(border=True):
        st.subheader(row["full_name"] or "—")
        st.caption(f"{users.ROLE_LABELS.get(row['role'], 'No role yet')} · "
                   f"{_status_text(row['status'])} · {_access_text(row, state_name)}")
        with st.expander("View details"):
            _details(row, state_name)
        t = st.tabs(["Role", "State/UT access", "Account status", "History"])
        with t[0]:
            _role_panel(actor, row, state_opts, state_name)
        with t[1]:
            _scope_panel(actor, row, state_opts, state_name)
        with t[2]:
            _status_panel(actor, row, state_opts, state_name)
        with t[3]:
            _audit_table(actor, users.admin_audit(actor, target_user_id=pick), state_name)


def _audit_table(actor, entries, state_name) -> None:
    if not entries:
        st.info("No administrator actions recorded yet.")
        return
    names = {r["user_id"]: f"{r['full_name']} ({r['email']})"
             for r in users.user_directory(actor, include_anonymised=True)}
    names[users.BOOTSTRAP_ACTOR] = "ADMIN_EMAILS secret"

    def scope(v):
        if not v:
            return "—"
        listed = ", ".join(state_name.get(c, c) for c in v.get("scope_states") or [])
        home = state_name.get(v.get("state_code"), v.get("state_code") or "—")
        return f"State: {home}; list: {listed or '—'}"

    st.dataframe([{"When": _when(e["at"]), "Action": e["action"].replace("_", " "),
                   "By": names.get(e["actor_id"], e["actor_id"]),
                   "Account": names.get(e["target_user_id"], e["target_user_id"]),
                   "Role": f"{users.ROLE_LABELS.get(e['old_role'], '—')} → "
                           f"{users.ROLE_LABELS.get(e['new_role'], '—')}",
                   "Status": f"{e['old_status'] or '—'} → {e['new_status'] or '—'}",
                   "State/UT before": scope(e["old_scope"]),
                   "State/UT after": scope(e["new_scope"]),
                   "Reason": e["reason"] or ""} for e in entries],
                 hide_index=True, width="stretch")


def render():
    actor = context.actor()
    if not authz.allowed(actor, "users.manage"):
        st.error("Administrators only.")
        return
    st.title("Administration")
    _show_flash()
    tabs = st.tabs(["User management", "Pending approvals", "Audit log", "Usage",
                    "Capacity & budget", "Backup", "Privacy actions"])
    state_opts = states.available_states()
    state_name = dict(state_opts)

    with tabs[0]:
        _user_management(actor, state_opts, state_name)

    with tabs[1]:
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
                    f"{r['purpose']}{(' — ' + r['purpose_other']) if r['purpose_other'] else ''}"
                    f"  \nRequested {_when(r['created_at'])}")
                row = {"user_id": r["user_id"], "full_name": r["full_name"],
                       "status": "pending", "requested_role": r["requested_role"],
                       "state_code": r["state_code"], "scope_states": []}
                _decision_controls(actor, row, state_opts, state_name, f"pa_{r['user_id']}")

    with tabs[2]:
        actions = ["approve", "reject", "suspend", "reactivate", "change_role", "change_scope",
                   "anonymise"]
        pick = st.selectbox("Action", [None, *actions], key="audit_action",
                            format_func=lambda a: "All actions" if a is None
                            else a.replace("_", " "))
        entries = users.admin_audit(actor, limit=1000)
        if pick:
            entries = [e for e in entries if e["action"] == pick]
        st.caption("Append-only record of administrator actions on accounts (latest 1,000).")
        _audit_table(actor, entries, state_name)

    with tabs[3]:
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

    with tabs[4]:
        _gauge("Database", admin.database_usage(actor))
        _gauge("Evidence file storage", admin.storage_usage(actor))
        b = admin.llm_budget_today(actor)
        if b["enabled"]:
            st.metric("AI polishing requests used today", f"{b['used']} / {b['budget']}",
                      f"{b['remaining']} remaining", delta_color="off")
        else:
            st.info("AI polishing is off (no GROQ_API_KEY). The toolkit uses template text.")

    with tabs[5]:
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

    with tabs[6]:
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
