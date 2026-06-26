"""Markdown export. Always available (no third-party deps)."""
from exporters import _textutil as T

DNA = "Data not available"


def policy_to_markdown(policy):
    lines = [f"# State Geospatial Policy — {policy['state_name']}", ""]
    if not policy.get("ai_used"):
        lines.append("*Generated from the framework template (no AI synthesis key set).*\n")
    for i, sec in enumerate(policy["sections"], 1):
        lines += [f"## {i}. {sec['title']}  _({T.section_kind(sec)})_", "",
                  T.clean_md(sec["title"], sec["body"]), ""]
    return "\n".join(lines)


def package_to_markdown(pkg):
    L = ["# State Geospatial Policy Toolkit Package", f"## {pkg['state_name']}", "",
         f"> **Note:** {T.DISCLAIMER}", ""]
    c = pkg["context"]
    L += ["### 1. State context summary",
          f"- Administrative type: {c['administrative_type']}",
          f"- Geography type: {c['geography_type']}",
          f"- Economy type: {c['economy_type']}",
          f"- Hazard profile: {c['hazard_profile']}",
          f"- Climate risk: {c['climate_risk_profile']}",
          f"- Major industries: {c['major_industries']}",
          f"- Recommended focus areas: {', '.join(c['focus_areas']) or DNA}", ""]

    L += ["### 2. Readiness assessment (self-assessed)"]
    r = pkg["readiness"]
    if r:
        band = pkg["gaps"].get("band") if pkg.get("gaps", {}).get("available") else ""
        band = f", {band}" if band else ""
        L += [f"- Tier: **{r['tier']}**{band} — composite **{r['composite_score']}/100**",
              f"- Self-assessed by **{r['created_by']}** on {r['created_at'][:10]} "
              "(self-assessment, not an independent audit)", "",
              "| Dimension | Score |", "|---|---|"]
        L += [f"| {d} | {s}/100 |" for d, s in r["dimension_scores"].items()]
        L.append("")
    else:
        L += ["- Not completed (no readiness score exists until an assessment is run).", ""]

    L += ["### 3. Gap analysis"]
    g = pkg["gaps"]
    if g.get("available"):
        L.append(f"- {g['summary']}")
        for cat, items in g["categories"].items():
            if items:
                L.append(f"\n**{cat} gaps**")
                L += [f"- {it}" for it in items]
        if g.get("data_to_source"):
            L.append("\n**Official statistics still to be sourced** "
                     "(reference data, not capability gaps)")
            L += [f"- {d}" for d in g["data_to_source"]]
        L.append("")
    else:
        L += [f"- Not completed — {g.get('reason', '')}", ""]

    L += ["### 4. Policy draft"]
    d = pkg["draft"]
    if d:
        for i, sec in enumerate(d["sections"], 1):
            L += [f"#### 4.{i} {sec['title']}  _({T.section_kind(sec)})_", "",
                  T.clean_md(sec["title"], sec["body"]), ""]
    else:
        L += ["- Not generated yet (use the Policy Drafting Tool).", ""]

    L += ["### 5. Compliance review (self-assessed)"]
    cm = pkg["compliance"]
    if cm:
        L.append(f"- Compliance score: {cm['score']}/100 — {cm['summary']} "
                 "(self-assessed against the framework's legal components)")
        for r_ in cm["results"]:
            L.append(f"- {r_['component']}: {r_['status']}")
        if cm.get("gaps"):
            L.append(f"- Priority gaps: {', '.join(cm['gaps'])}")
        L.append("")
    else:
        L += ["- Not completed (use the Legal Compliance Checker).", ""]

    L += ["### 6. Implementation roadmap"]
    rm = pkg["roadmap"]
    if rm:
        L.append(f"- Capacity tier: {rm['tier']}")
        if rm.get("priority_actions"):
            L.append("- _Year 1 leads with the foundational priorities drawn from your "
                     "gap analysis (marked “Foundational”), ahead of the phased ambitions._")
        for horizon, items in rm["horizons"].items():
            L.append(f"\n**{horizon}**")
            L += [f"- {it}" for it in items]
        if pkg.get("draft"):
            L += ["", "_KPIs are listed in the policy draft (section 4.10)._", ""]
        else:
            L += ["", "**KPIs**"] + [f"- {k}" for k in rm["kpis"]] + [""]
    else:
        L += ["- Not generated yet (use the Roadmap Generator).", ""]

    L += ["### 7. Best-practice references"]
    for b in pkg["best_practices"]:
        L.append(f"- **{b['name']}** — {b['summary']} _Lesson: {b['lesson']}_")
    L.append("")

    L += ["### 8. Next-step checklist"]
    for label, done in pkg["checklist"]:
        L.append(f"- [{'x' if done else ' '}] {label}")
    if pkg["next_steps"]:
        L += ["", "**Recommended next steps:**"] + [f"- {s}" for s in pkg["next_steps"]]
    return "\n".join(L)