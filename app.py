"""Streamlit dashboard for Web Tracking Bot (Final Synced)."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import agent_core
import alerts
import db
import demo_lab
import llm_summary
import monitor
import price_checker
import pruning

st.set_page_config(page_title="Web Tracking Bot", page_icon="🤖", layout="wide")
db.init_db()
demo_lab.start_server()

VERDICT_STYLE = {
    "Fair": ("✅", "green"),
    "Slightly High": ("⚠️", "orange"),
    "Overpriced": ("🚨", "red"),
    "No Reference": ("ℹ️", "gray"),
}


def flash(msg: str, level: str = "success") -> None:
    st.session_state.setdefault("_flashes", []).append((level, msg))


def render_flashes() -> None:
    for level, msg in st.session_state.pop("_flashes", []):
        getattr(st, level)(msg)


def render_in_app_alerts() -> None:
    msgs = st.session_state.pop("in_app_popup", [])
    for m in msgs:
        st.toast(m, icon="🔔")
        st.warning("🔔 **IN-APP ALERT:** " + m)


def build_watcher_context(watcher_id: int) -> str:
    w = db.get_watcher(watcher_id)
    if not w:
        return ""

    parts = [
        "=== WATCHER ===",
        "ID: #" + str(w["id"]),
        "Name: " + str(w["name"]),
        "Kind: " + str(w["kind"]),
        "URL: " + str(w["url"]),
        "Keywords: " + (w["keywords"] or "(none)"),
        "CURRENT STATUS: " + str(w["last_status"]),
        "Last checked: " + str(w["last_checked"] or "never"),
    ]

    if str(w["url"]).startswith(demo_lab.BASE_URL):
        cur = demo_lab.get_state()
        parts.extend([
            "",
            "=== CURRENT LIVE SERVER STATE ===",
            "Notice Deadline: " + cur["notice_deadline"],
            "Notice Fee: " + cur["notice_fee"],
            "Product Price: " + cur["product_currency"] + " " + f"{cur['product_price']:.2f}",
            "Competitor Price: " + cur["product_currency"] + " " + f"{cur['competitor_price']:.2f}",
        ])

    changes = db.list_change_logs(watcher_id, limit=5)
    parts.append("")
    parts.append("=== RECENT CHANGE LOGS / DIFFS (last 5) ===")
    if not changes:
        parts.append("(no change logs recorded yet)")
    else:
        for c in changes:
            parts.append("--- Change #" + str(c["id"]) + " at " + str(c["created_at"]) + " ---")
            parts.append("Similarity: " + str(round(c["similarity"] or 0, 1)) + "%")
            diff = c.get("diff_text") or ""
            if len(diff) > 1200:
                diff = diff[:1200] + "\n... (truncated)"
            parts.append(diff)

    if w["kind"] == "product":
        hist = db.get_price_history(watcher_id, limit=10)
        parts.append("")
        parts.append("=== PRICE HISTORY (last 10) ===")
        if not hist:
            parts.append("(no price records yet)")
        else:
            for h in hist:
                cur_c = h.get("currency") or ""
                parts.append(
                    "- " + str(h["recorded_at"]) + ": " + cur_c + " "
                    + f"{h['price']:.2f} (" + str(h.get("title") or "") + ")"
                )

    snap = db.get_latest_snapshot(watcher_id)
    if snap:
        content = snap.get("content") or ""
        if len(content) > 800:
            content = content[:800] + "\n... (truncated)"
        parts.append("")
        parts.append("=== LATEST SAVED SNAPSHOT ===")
        parts.append(content)

    return "\n".join(parts)


render_flashes()
render_in_app_alerts()

st.title("🤖 Web Tracking Bot — Intelligent Agent")
st.caption("Autonomous Sense → Think → Act loop with live demo environment, price fairness & WhatsApp/Email alerts.")

with st.sidebar:
    st.header("Status")
    s = db.stats()
    st.metric("Watchers", s["watchers"])
    st.metric("Snapshots", s["snapshots"])
    st.metric("Change logs", s["change_logs"])
    st.metric("Price records", s["price_history"])
    st.divider()
    if st.button("🔔 Test In-App Alert", use_container_width=True):
        alerts.dispatch(None, "test", "Test in-app alert working!", channels=["in_app"])
        st.rerun()
    if st.button("🧹 Prune old records", use_container_width=True):
        flash("Pruned: " + str(pruning.prune_all()))
        st.rerun()

tabs = st.tabs([
    "🤖 Live Agent Lab",
    "📋 Watchlist",
    "🔍 Changes & Diffs",
    "💰 Price Checker",
    "💬 Chat",
    "🔔 Alerts Log",
    "⚙️ Settings",
    "🧪 Diagnostics",
])
tab_live, tab_watch, tab_changes, tab_price, tab_chat, tab_alerts, tab_settings, tab_diag = tabs

# ===========================================================================
# 1. LIVE AGENT LAB
# ===========================================================================
with tab_live:
    st.markdown("### 🤖 Autonomous Web Agent — Sense → Think → Act")
    st.caption("Local Dynamic Environment: " + demo_lab.BASE_URL)

    all_w = db.list_watchers()
    existing_by_url = {}
    for w in all_w:
        existing_by_url.setdefault(w["url"], w)

    notice_url = demo_lab.BASE_URL + "/notice"
    product_url = demo_lab.BASE_URL + "/product"
    comp_url = demo_lab.BASE_URL + "/competitor"

    for w in all_w:
        if w["url"] in (notice_url, product_url, comp_url):
            keep_id = existing_by_url[w["url"]]["id"]
            if w["id"] != keep_id:
                db.delete_watcher(w["id"])

    if notice_url not in existing_by_url:
        wid_notice = db.add_watcher("Demo: Scholarship Notice", notice_url, "notice", keywords="Deadline, Fee")
    else:
        wid_notice = existing_by_url[notice_url]["id"]

    if product_url not in existing_by_url:
        wid_product = db.add_watcher("Demo: Product Store", product_url, "product")
    else:
        wid_product = existing_by_url[product_url]["id"]

    if not any(s["url"] == comp_url for s in db.list_market_sources(wid_product)):
        db.add_market_source(wid_product, "Demo Competitor", comp_url)

    if st.session_state.pop("_stop_auto_sim_requested", False):
        st.session_state["auto_sim"] = False
        st.session_state.pop("auto_sim_widget", None)

    def _on_auto_sim_change() -> None:
        st.session_state["auto_sim"] = bool(st.session_state.get("auto_sim_widget", False))

    c1, c2 = st.columns([2, 2])
    live_on = c1.checkbox("🔴 Live Auto-Polling (Sense every 5s)", value=False, key="live_poll")
    auto_sim = c2.checkbox(
        "🎬 Auto-Play Scenario (stops at end)",
        value=bool(st.session_state.get("auto_sim", False)),
        key="auto_sim_widget",
        on_change=_on_auto_sim_change,
    )

    run_every = "5s" if live_on else None

    @st.fragment(run_every=run_every)
    def live_agent_panel():
        auto_on = bool(st.session_state.get("auto_sim", False))

        if live_on:
            if auto_on:
                cur_i = int(demo_lab.get_state().get("scenario_index", 0))
                if cur_i < demo_lab.scenario_count() - 1:
                    demo_lab.next_scenario()
                    agent_core.run_agent_step(wid_notice)
                    agent_core.run_agent_step(wid_product)
                    st.rerun(scope="app")
                else:
                    st.session_state["auto_sim"] = False
                    st.session_state["_stop_auto_sim_requested"] = True
                    st.rerun(scope="app")
            else:
                agent_core.run_agent_step(wid_notice)
                agent_core.run_agent_step(wid_product)

        ag = agent_core.AGENT_STATE
        st.markdown("#### ⚡ Agent Output & Execution Status")
        a1, a2, a3 = st.columns(3)
        a1.metric("Agent State", ag["status"])
        a2.metric("Last Action", ag["last_action"])
        a3.metric("Mode", "🟢 ACTIVE" if live_on else "⏸️ MANUAL")
        if ag["last_event"]:
            st.info("Execution Log: " + ag["last_event"])

        cur_s = demo_lab.get_state()
        idx_s = int(cur_s.get("scenario_index", 0))
        st.markdown(
            "**🌐 Current Server State** (scenario " + str(idx_s) + "/"
            + str(demo_lab.scenario_count() - 1) + " — "
            + demo_lab.scenario_label(idx_s) + ")"
        )
        st.code(
            "Notice Deadline: " + cur_s["notice_deadline"]
            + "\nNotice Fee: " + cur_s["notice_fee"]
            + "\nProduct Price: " + cur_s["product_currency"] + " " + f"{cur_s['product_price']:.2f}"
            + "\nCompetitor Price: " + cur_s["product_currency"] + " " + f"{cur_s['competitor_price']:.2f}",
            language="text",
        )

        st_data = db.stats()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Agent Loop", "🟢 RUNNING" if live_on else "⏸️ MANUAL")
        m2.metric("Snapshots", st_data["snapshots"])
        m3.metric("Changes Logged", st_data["change_logs"])
        m4.metric("Price Records", st_data["price_history"])

        w1 = db.get_watcher(wid_notice)
        w2 = db.get_watcher(wid_product)
        st.caption(
            "Notice last check: " + str(w1["last_status"] if w1 else "—")
            + "  |  Product last check: " + str(w2["last_status"] if w2 else "—")
        )

    live_agent_panel()

    st.divider()
    st.markdown("#### 🧪 Live Environment Control (Inject Changes)")

    cur_m = demo_lab.get_state()
    st1, st2, st3 = st.columns(3)

    with st1:
        with st.form("notice_change_form"):
            st.markdown("**📢 Notice Portal**")
            nd = st.text_input("Deadline", value=cur_m["notice_deadline"])
            nf = st.text_input("Fee", value=cur_m["notice_fee"])
            if st.form_submit_button("✏️ Change Notice Page"):
                demo_lab.update_notice(deadline=nd, fee=nf)
                res = agent_core.run_agent_step(wid_notice)
                flash("Notice updated -> Status: " + str(res.get("status")))
                st.rerun(scope="app")

    with st2:
        with st.form("product_change_form"):
            st.markdown("**🛒 Product Store**")
            np = st.number_input(
                "Product Price", min_value=1.0,
                value=float(cur_m["product_price"]), step=10.0,
            )
            if st.form_submit_button("✏️ Change Product Price"):
                demo_lab.update_product(price=np)
                res = agent_core.run_agent_step(wid_product)
                flash("Product updated -> Verdict: " + str(res.get("verdict", res.get("error"))))
                st.rerun(scope="app")

    with st3:
        with st.form("competitor_change_form"):
            st.markdown("**🏪 Competitor Price**")
            cp = st.number_input(
                "Competitor Price", min_value=1.0,
                value=float(cur_m["competitor_price"]), step=10.0,
            )
            if st.form_submit_button("✏️ Change Competitor Price"):
                demo_lab.update_competitor(cp)
                agent_core.run_agent_step(wid_product)
                flash("Competitor updated.")
                st.rerun(scope="app")

    st.divider()
    b1, b2, b3, b4 = st.columns(4)
    if b1.button("▶️ Next Scripted Change", use_container_width=True):
        demo_lab.next_scenario()
        agent_core.run_agent_step(wid_notice)
        agent_core.run_agent_step(wid_product)
        flash("Advanced scenario step & sensed.")
        st.rerun(scope="app")
    if b2.button("👁️ Sense Notice Now", use_container_width=True):
        agent_core.run_agent_step(wid_notice)
        st.rerun(scope="app")
    if b3.button("👁️ Sense Product Now", use_container_width=True):
        agent_core.run_agent_step(wid_product)
        st.rerun(scope="app")
    if b4.button("🔄 Reset Demo Environment", use_container_width=True):
        demo_lab.reset_all()
        agent_core.AGENT_STATE.update({"status": "IDLE", "last_action": "None", "last_event": ""})
        st.session_state["auto_sim"] = False
        st.session_state.pop("auto_sim_widget", None)
        flash("Environment reset.")
        st.rerun(scope="app")

# ===========================================================================
# 2. WATCHLIST
# ===========================================================================
with tab_watch:
    with st.expander("➕ Add new watcher", expanded=False):
        with st.form("add_watcher_form"):
            c1, c2 = st.columns([2, 1])
            name = c1.text_input("Name")
            kind = c2.selectbox("Kind", ["notice", "product"])
            url = st.text_input("URL")
            keywords = st.text_input("Keywords (comma separated; optional)")
            submitted = st.form_submit_button("Add watcher")
        if submitted:
            if not name.strip() or not url.strip():
                st.error("Name and URL required.")
            else:
                wid = db.add_watcher(name, url, kind, keywords)
                with st.spinner("Running baseline check..."):
                    res = agent_core.run_agent_step(wid)
                if res.get("ok"):
                    flash(f"Watcher #{wid} added -> {res.get('status') or res.get('verdict')}")
                else:
                    flash(f"Watcher #{wid} added, but first check failed: {res.get('error')}", "error")
                st.rerun()

    watchers = db.list_watchers()
    if not watchers:
        st.info("No watchers yet.")
    else:
        df = pd.DataFrame(watchers)
        view = df[["id", "name", "kind", "active", "last_status", "last_checked", "url"]].copy()
        view["active"] = view["active"].map({1: "✅", 0: "⏸️"})
        st.dataframe(view, use_container_width=True, hide_index=True)

        by_id = {w["id"]: w for w in watchers}
        sel = st.selectbox(
            "Select watcher", list(by_id),
            format_func=lambda i: f"#{i} · {by_id[i]['name']} · {by_id[i]['kind']}",
        )
        w = by_id[sel]

        c1, c2, c3, c4 = st.columns(4)
        if c1.button("🔍 Check now", use_container_width=True):
            with st.spinner("Checking..."):
                res = agent_core.run_agent_step(sel)
            if res.get("ok"):
                flash("Checked #" + str(sel) + ": " + str(res.get("status") or res.get("verdict")))
            else:
                flash("Failed: " + str(res.get("error")), "error")
            st.rerun()
        if c2.button("⏸️ Pause" if w["active"] else "▶️ Resume", use_container_width=True):
            db.set_watcher_active(sel, 0 if w["active"] else 1)
            st.rerun()
        if c3.button("🗑️ Delete", use_container_width=True):
            db.delete_watcher(sel)
            flash("Watcher #" + str(sel) + " deleted.", "warning")
            st.rerun()
        if c4.button("🔁 Check all active", use_container_width=True):
            for ww in db.list_watchers(active_only=True):
                agent_core.run_agent_step(ww["id"])
            flash("Checked all active.")
            st.rerun()

        with st.expander("✏️ Edit selected watcher"):
            with st.form("edit_watcher_form"):
                e_name = st.text_input("Name", value=w["name"])
                e_kind = st.selectbox(
                    "Kind", ["notice", "product"],
                    index=0 if w["kind"] == "notice" else 1,
                )
                e_url = st.text_input("URL", value=w["url"])
                e_kw = st.text_input("Keywords (comma separated; optional)", value=w.get("keywords") or "")
                reset_hist = st.checkbox(
                    "Reset old snapshots / change logs / price history (URL badla hai to tick karein)",
                    value=False,
                )
                if st.form_submit_button("💾 Save changes"):
                    if not e_name.strip() or not e_url.strip():
                        st.error("Name and URL required.")
                    else:
                        db.update_watcher(sel, e_name, e_url, e_kind, e_kw, reset_history=reset_hist)
                        with st.spinner("Re-checking updated watcher..."):
                            agent_core.run_agent_step(sel)
                        flash("Watcher #" + str(sel) + " updated & checked.")
                        st.rerun()

# ===========================================================================
# 3. CHANGES & DIFFS
# ===========================================================================
with tab_changes:
    watchers = db.list_watchers()
    if not watchers:
        st.info("No watchers.")
    else:
        by_id = {w["id"]: w for w in watchers}
        sel = st.selectbox(
            "Watcher", list(by_id),
            format_func=lambda i: f"#{i} · {by_id[i]['name']} · {by_id[i]['kind']}",
            key="changes_sel",
        )
        logs = db.list_change_logs(sel, limit=50)
        if not logs:
            st.info("No changes logged yet for this watcher.")
        else:
            ldf = pd.DataFrame(logs)[["id", "created_at", "similarity", "old_hash", "new_hash"]]
            st.dataframe(ldf, use_container_width=True, hide_index=True)
            lid = st.selectbox("Inspect change log", [l["id"] for l in logs])
            log = db.get_change_log(lid)
            st.write("**Similarity:** " + f"{log['similarity']:.2f}%" + " · **When:** " + str(log["created_at"]))
            diff_text = log["diff_text"] or ""
            kw = st.text_input("Keyword filter on added lines", key="kw_filter")
            shown = monitor.filter_added_lines(diff_text, kw) if kw else diff_text
            st.code(shown, language="diff")

# ===========================================================================
# 4. PRICE CHECKER
# ===========================================================================
with tab_price:
    watchers = db.list_watchers()
    products = [w for w in watchers if w["kind"] == "product"]
    if not products:
        st.info("No product watchers.")
    else:
        by_id = {w["id"]: w for w in products}
        sel = st.selectbox(
            "Product watcher", list(by_id),
            format_func=lambda i: f"#{i} · {by_id[i]['name']}",
            key="price_sel",
        )
        market_ref = st.number_input("Manual reference price (0 = auto)", min_value=0.0, value=0.0, step=1.0)
        if st.button("💰 Run price check"):
            res = price_checker.check_price(sel, market_reference=(market_ref if market_ref > 0 else None))
            st.session_state["price_result"] = (sel, res)

        stored = st.session_state.get("price_result")
        if stored and stored[0] == sel:
            res = stored[1]
            if not res.get("ok"):
                st.error("Failed: " + str(res.get("error")))
            else:
                verdict = res["verdict"]
                emoji, color = VERDICT_STYLE.get(verdict, ("ℹ️", "gray"))
                st.markdown("### " + str(res["title"] or "(no title)"))
                c1, c2, c3 = st.columns(3)
                c1.metric("Current price", (str(res["currency"] or "") + " " + f"{res['price']:.2f}").strip())
                c2.metric("Reference", f"{res['reference']:.2f}" if res["reference"] is not None else "—")
                c3.metric("Delta", f"{res['delta_pct']:+.1f}%" if res["delta_pct"] is not None else "—")
                st.markdown("**Verdict:** :" + color + "[" + emoji + " " + verdict + "]")
                st.caption("Reference source: " + str(res["reference_source"]))

        hist = db.get_price_history(sel, limit=90)
        if hist:
            hdf = pd.DataFrame(hist)
            hdf["recorded_at"] = pd.to_datetime(hdf["recorded_at"])
            st.line_chart(hdf.set_index("recorded_at")["price"])
            st.dataframe(hdf[["recorded_at", "title", "price", "currency"]],
                         use_container_width=True, hide_index=True)

# ===========================================================================
# 5. CHAT
# ===========================================================================
with tab_chat:
    watchers = db.list_watchers()
    if not watchers:
        st.info("Add a watcher first.")
    else:
        if not llm_summary.is_configured():
            st.warning("⚠️ LLM not configured. Go to ⚙️ Settings and add API key.")

        by_id = {w["id"]: w for w in watchers}
        default_idx = 0
        for idx, wid in enumerate(by_id.keys()):
            if by_id[wid]["kind"] == "product":
                default_idx = idx
                break
        sel = st.selectbox(
            "Chat about which watcher?",
            list(by_id),
            index=default_idx,
            format_func=lambda i: f"#{i} · {by_id[i]['name']} · {by_id[i]['kind']} · {by_id[i]['last_status']}",
            key="chat_sel",
        )
        w = by_id[sel]

        st.markdown("### 💬 " + str(w["name"]))
        st.caption(
            "ID: #" + str(w["id"]) + " · URL: " + str(w["url"])
            + " · Kind: " + str(w["kind"])
            + " · Status: " + str(w["last_status"])
            + " · Checked: " + str(w["last_checked"] or "never")
        )

        chat_key = "chat_history_" + str(sel)
        if chat_key not in st.session_state:
            st.session_state[chat_key] = []
        history = st.session_state[chat_key]

        if not history:
            st.info("Ask anything — agent will sense the live page first, then answer from the latest state.")
        else:
            for msg in history:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

        with st.form("chat_form", clear_on_submit=True):
            c1, c2, c3 = st.columns([5, 1, 1])
            prompt = c1.text_input("Your question", placeholder="What changed in latest update?", label_visibility="collapsed")
            send = c2.form_submit_button("Send", use_container_width=True)
            clear = c3.form_submit_button("Clear", use_container_width=True)

        if clear:
            st.session_state[chat_key] = []
            st.rerun()

        if send and prompt.strip():
            if str(w["url"]).startswith(demo_lab.BASE_URL):
                agent_core.run_agent_step(sel)
            st.session_state[chat_key].append({"role": "user", "content": prompt.strip()})
            with st.spinner("Agent sensing & thinking..."):
                ctx = build_watcher_context(sel)
                trimmed = st.session_state[chat_key][-10:]
                reply = llm_summary.chat(trimmed, context=ctx)
            st.session_state[chat_key].append({"role": "assistant", "content": reply})
            st.rerun()

# ===========================================================================
# 6. ALERTS LOG
# ===========================================================================
with tab_alerts:
    st.subheader("🔔 Alerts Log")

    c1, c2, c3 = st.columns(3)
    if c1.button("📧 Send Full Overview Email", use_container_width=True):
        with st.spinner("Building overview email..."):
            results = alerts.send_overview_email(extra_note="Manual from Alerts Log")
        for r in results:
            if r["ok"]:
                st.success(f"{r['channel']}: ✅ {r['info']}")
            else:
                st.error(f"{r['channel']}: ❌ {r['info']}")
        st.rerun()

    if c2.button("🔄 Check All Active + Overview Email", use_container_width=True):
        with st.spinner("Checking all watchers & sending overview..."):
            for ww in db.list_watchers(active_only=True):
                agent_core.run_agent_step(ww["id"])
            results = alerts.send_overview_email(extra_note="Check-all cycle")
        for r in results:
            if r["ok"]:
                st.success(f"{r['channel']}: ✅ {r['info']}")
            else:
                st.error(f"{r['channel']}: ❌ {r['info']}")
        st.rerun()

    if c3.button("📤 Send Test Alert", use_container_width=True):
        results = alerts.send_test_alert()
        for r in results:
            (st.success if r["ok"] else st.error)(
                f"{r['channel']}: {'✅' if r['ok'] else '❌'} {r['info']}"
            )
        st.rerun()

    with st.expander("👁️ Preview Overview Report (text)"):
        ov = alerts.build_overview()
        st.code(alerts.overview_to_text(ov, "Preview only"), language="text")

    rows = db.list_alerts(limit=200)
    if not rows:
        st.info("No alerts logged yet.")
    else:
        adf = pd.DataFrame(rows)
        adf["watcher_name"] = adf["watcher_name"].fillna("System / Digest")
        adf["success"] = adf["success"].map({1: "✅ Sent", 0: "❌ Failed"})
        adf["message"] = adf["message"].str.replace("\n", " ", regex=False).str[:160]
        st.dataframe(
            adf[["id", "created_at", "watcher_name", "kind", "channel", "success", "message"]],
            use_container_width=True, hide_index=True,
        )

# ===========================================================================
# 7. SETTINGS
# ===========================================================================
with tab_settings:
    st.subheader("LLM Settings (Gemini / OpenAI-compatible)")
    with st.form("llm_settings"):
        api_key = st.text_input("API key", value=db.get_setting("llm_api_key", ""), type="password")
        base_url = st.text_input(
            "Base URL",
            value=db.get_setting("llm_base_url", "https://generativelanguage.googleapis.com/v1beta/openai"),
        )
        model = st.text_input(
            "Model",
            value=db.get_setting("llm_model", "gemini-3.5-flash-lite"),
        )
        saved = st.form_submit_button("💾 Save LLM Settings")
    if saved:
        db.set_setting("llm_api_key", api_key.strip())
        db.set_setting("llm_base_url", base_url.strip().rstrip("/"))
        db.set_setting("llm_model", model.strip())
        flash("LLM settings saved.")
        st.rerun()

    st.divider()
    st.subheader("Alerts Setup (WhatsApp + Email + In-App)")

    ch_raw = db.get_setting("alert_channels", "in_app,email")
    if isinstance(ch_raw, list):
        ch_raw = ",".join(ch_raw)
    default_channels = [c.strip() for c in str(ch_raw).split(",") if c.strip()]
    default_channels = [c for c in default_channels if c in ("in_app", "whatsapp", "email")]
    if not default_channels:
        default_channels = ["in_app"]

    with st.form("alert_settings"):
        channels = st.multiselect(
            "Enabled alert channels",
            ["in_app", "whatsapp", "email"],
            default=default_channels,
        )

        digest_on_change = st.checkbox(
            "Send full overview email automatically on every change/verdict",
            value=bool(db.get_setting("digest_on_change", False)),
        )
        overview_llm = st.checkbox(
            "Include AI Summary at top of overview email (LLM)",
            value=bool(db.get_setting("overview_llm_summary", True)),
        )

        st.markdown("**📱 WhatsApp (CallMeBot)**")
        wa_phone = st.text_input(
            "Your WhatsApp number (with country code)",
            value=db.get_setting("whatsapp_phone", ""),
            placeholder="+923001234567",
        )
        wa_apikey = st.text_input(
            "CallMeBot API Key",
            value=db.get_setting("whatsapp_apikey", ""),
            type="password",
        )

        st.markdown("**📧 Email (SMTP — Gmail App Password works)**")
        c1, c2 = st.columns(2)
        smtp_host = c1.text_input("SMTP host", value=db.get_setting("smtp_host", "smtp.gmail.com"))
        smtp_port = c2.text_input("SMTP port", value=str(db.get_setting("smtp_port", "587")))
        c3, c4 = st.columns(2)
        smtp_user = c3.text_input("SMTP user (from email)", value=db.get_setting("smtp_user", ""))
        smtp_password = c4.text_input(
            "SMTP password (App Password)",
            value=db.get_setting("smtp_password", ""),
            type="password",
        )
        alert_email_to = st.text_input(
            "Send alerts to (email)",
            value=db.get_setting("alert_email_to", ""),
        )

        if st.form_submit_button("💾 Save Alert Settings"):
            db.set_setting("alert_channels", ",".join(channels) or "in_app")
            db.set_setting("digest_on_change", bool(digest_on_change))
            db.set_setting("overview_llm_summary", bool(overview_llm))
            db.set_setting("whatsapp_phone", wa_phone.strip())
            db.set_setting("whatsapp_apikey", wa_apikey.strip())
            db.set_setting("smtp_host", smtp_host.strip())
            db.set_setting("smtp_port", smtp_port.strip() or "587")
            db.set_setting("smtp_user", smtp_user.strip())
            db.set_setting("smtp_password", smtp_password.strip())
            db.set_setting("alert_email_to", alert_email_to.strip())
            flash("Alert settings saved.")
            st.rerun()

    st.divider()
    st.subheader("Scheduler & Agent Defaults")
    scfg = db.get_setting("scheduler_config", {}) or {}
    if isinstance(scfg, str):
        try:
            scfg = json.loads(scfg)
        except Exception:
            scfg = {}
    with st.form("sched_settings"):
        c1, c2 = st.columns(2)
        interval = c1.number_input("Interval (seconds)", min_value=30, value=int(scfg.get("interval_seconds", 3600)), step=60)
        sim_thresh = c2.slider("Similarity threshold", 50, 100, value=int(scfg.get("similarity_threshold", 100)))
        saved2 = st.form_submit_button("💾 Save Scheduler Settings")
    if saved2:
        db.set_setting("scheduler_config", {
            "interval_seconds": int(interval),
            "similarity_threshold": float(sim_thresh),
        })
        flash("Scheduler settings saved.")
        st.rerun()

# ===========================================================================
# 8. DIAGNOSTICS
# ===========================================================================
with tab_diag:
    st.subheader("Fetch & Preview")
    test_url = st.text_input("URL to test", key="test_url")
    if st.button("Fetch & preview"):
        try:
            html = monitor.fetch_html(test_url)
            text = monitor.extract_clean_text(html)
            st.success(f"Fetched {len(html)} chars -> {len(text)} chars clean text")
            st.text_area("Clean text", text[:3000], height=250)
        except Exception as e:
            st.error("Fetch failed: " + str(e))

    st.divider()
    st.subheader("Environment")
    st.write("DB path: `" + db._db_path() + "`")
    st.write("Demo Lab URL: `" + demo_lab.BASE_URL + "`")
    st.write("LLM configured: " + ("✅" if llm_summary.is_configured() else "❌"))