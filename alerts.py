"""Alert dispatcher: in_app + WhatsApp + Email + Full Overview Digest (with LLM summary)."""

from __future__ import annotations

import html as htmllib
import os
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage

import requests

import db
import llm_summary


def _cfg(key: str, default: str = "") -> str:
    val = db.get_setting(key)
    if val is None or val == "":
        val = os.environ.get(key.upper(), default)
    return str(val)


def _channels() -> list[str]:
    raw = _cfg("alert_channels", "in_app")
    return [c.strip().lower() for c in str(raw).split(",") if c.strip()]


def send_in_app(message: str) -> tuple[bool, str]:
    try:
        import streamlit as st
        st.session_state.setdefault("in_app_popup", []).append(message)
    except Exception:
        pass
    return True, "shown in dashboard"


def send_whatsapp(text: str) -> tuple[bool, str]:
    phone = _cfg("whatsapp_phone").strip()
    apikey = _cfg("whatsapp_apikey").strip()
    if not phone or not apikey:
        return False, "missing whatsapp_phone / whatsapp_apikey"
    try:
        r = requests.get(
            "https://api.callmebot.com/whatsapp.php",
            params={"phone": phone, "text": text, "apikey": apikey},
            timeout=15,
        )
        if r.status_code != 200:
            return False, "HTTP " + str(r.status_code)
        low = (r.text or "").strip().lower()
        if low.startswith("error") or "invalid apikey" in low or "not allowed" in low:
            return False, (r.text or "")[:150]
        return True, "sent to WhatsApp"
    except Exception as e:
        return False, str(e)


def send_email(subject: str, body: str, html_body: str | None = None) -> tuple[bool, str]:
    host = _cfg("smtp_host").strip()
    to = _cfg("alert_email_to").strip()
    if not host or not to:
        return False, "missing smtp_host / alert_email_to"

    port = int(_cfg("smtp_port", "587") or 587)
    user = _cfg("smtp_user").strip()
    pwd = _cfg("smtp_password").strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user or "webtrackingbot@localhost"
    msg["To"] = to
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20) as s:
                if user and pwd:
                    s.login(user, pwd)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as s:
                s.starttls()
                if user and pwd:
                    s.login(user, pwd)
                s.send_message(msg)
        return True, "email sent"
    except Exception as e:
        return False, str(e)


def build_overview() -> dict:
    watchers = sorted(db.list_watchers(), key=lambda w: w["id"])
    sections = []
    for w in watchers:
        sec = {
            "id": w["id"],
            "name": w["name"],
            "kind": w["kind"],
            "url": w["url"],
            "keywords": w.get("keywords") or "",
            "status": w.get("last_status"),
            "last_checked": w.get("last_checked"),
            "changes": db.list_change_logs(w["id"], limit=3),
            "prices": [],
            "latest_price": None,
            "snapshot_excerpt": "",
        }
        sec["latest_change"] = sec["changes"][0] if sec["changes"] else None
        if w["kind"] == "product":
            hist = db.get_price_history(w["id"], limit=5)
            sec["prices"] = hist
            sec["latest_price"] = hist[-1] if hist else None
        snap = db.get_latest_snapshot(w["id"])
        if snap:
            txt = snap.get("content") or ""
            sec["snapshot_excerpt"] = txt[:400] + ("..." if len(txt) > 400 else "")
        sections.append(sec)

    traces = db.list_agent_traces(limit=1)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stats": db.stats(),
        "sections": sections,
        "last_trace": traces[0] if traces else None,
    }


def overview_to_text(ov: dict, extra_note: str = "") -> str:
    lines = ["WEB TRACKING BOT - OVERVIEW REPORT",
             "Generated: " + ov["generated_at"]]
    if extra_note:
        lines.append("Note: " + extra_note)
    s = ov["stats"]
    lines.append(
        "Watchers: " + str(s["watchers"]) + " | Snapshots: " + str(s["snapshots"])
        + " | Changes: " + str(s["change_logs"]) + " | Prices: " + str(s["price_history"])
    )
    lt = ov.get("last_trace")
    if lt:
        lines.append("Last agent action: [" + str(lt["phase"]) + "] " + str(lt["detail"]))
    lines.append("=" * 60)

    if not ov["sections"]:
        lines.append("No watchers configured.")
        return "\n".join(lines)

    for sec in ov["sections"]:
        lines.append("")
        lines.append("[" + str(sec["kind"]).upper() + "] #" + str(sec["id"])
                     + " - " + str(sec["name"]))
        lines.append("URL: " + str(sec["url"]))
        if sec["keywords"]:
            lines.append("Keywords: " + str(sec["keywords"]))
        lines.append("Status: " + str(sec["status"] or "never")
                     + " | Last checked: " + str(sec["last_checked"] or "never"))

        lc = sec["latest_change"]
        if lc:
            lines.append("Latest change #" + str(lc["id"]) + " at " + str(lc["created_at"])
                         + " (similarity " + f"{lc['similarity']:.1f}%):")
            diff = lc.get("diff_text") or ""
            if len(diff) > 1200:
                diff = diff[:1200] + "\n... (truncated)"
            lines.append(diff)
        else:
            lines.append("No changes recorded yet.")

        if sec["kind"] == "product":
            lp = sec["latest_price"]
            if lp:
                cur = lp.get("currency") or ""
                lines.append("Latest price: " + cur + " " + f"{lp['price']:.2f}"
                             + " at " + str(lp["recorded_at"]))
            if sec["prices"]:
                lines.append("Recent price history:")
                for h in sec["prices"]:
                    cur = h.get("currency") or ""
                    lines.append("  - " + str(h["recorded_at"]) + ": " + cur
                                 + " " + f"{h['price']:.2f}")

        if sec["snapshot_excerpt"]:
            lines.append("Current page excerpt:")
            lines.append(sec["snapshot_excerpt"])
        lines.append("-" * 50)
    return "\n".join(lines)


def overview_to_html(ov: dict, extra_note: str = "",
                     ai_summary: str | None = None) -> str:
    esc = htmllib.escape
    parts = [
        "<html><body style='font-family:Arial,sans-serif;font-size:14px;color:#222;'>",
        "<h2>🤖 Web Tracking Bot — Overview Report</h2>",
        "<p><b>Generated:</b> " + esc(ov["generated_at"]),
    ]
    if extra_note:
        parts.append("<br><b>Note:</b> " + esc(extra_note))
    s = ov["stats"]
    parts.append(
        "<br><b>Watchers:</b> " + str(s["watchers"])
        + " &nbsp; <b>Snapshots:</b> " + str(s["snapshots"])
        + " &nbsp; <b>Changes:</b> " + str(s["change_logs"])
        + " &nbsp; <b>Price records:</b> " + str(s["price_history"]) + "</p>"
    )

    if ai_summary:
        parts.append(
            "<div style='background:#eef6ff;border:1px solid #cfe2ff;"
            "padding:10px 12px;border-radius:6px;margin:10px 0;'>"
            "<b>🧠 AI Summary</b><br>"
            + esc(ai_summary).replace("\n", "<br>")
            + "</div>"
        )

    lt = ov.get("last_trace")
    if lt:
        parts.append("<p><b>Last agent action:</b> [" + esc(str(lt["phase"])) + "] "
                     + esc(str(lt["detail"])) + " <i>("
                     + esc(str(lt["created_at"])) + ")</i></p>")

    if not ov["sections"]:
        parts.append("<p>No watchers configured.</p>")

    for sec in ov["sections"]:
        parts.append("<hr>")
        parts.append("<h3>[" + esc(str(sec["kind"]).upper()) + "] #" + str(sec["id"])
                     + " — " + esc(str(sec["name"])) + "</h3>")
        parts.append("<p><b>URL:</b> <a href='" + esc(str(sec["url"])) + "'>"
                     + esc(str(sec["url"])) + "</a>")
        if sec["keywords"]:
            parts.append("<br><b>Keywords:</b> " + esc(str(sec["keywords"])))
        parts.append("<br><b>Status:</b> " + esc(str(sec["status"] or "never"))
                     + " &nbsp; <b>Last checked:</b> "
                     + esc(str(sec["last_checked"] or "never")) + "</p>")

        lc = sec["latest_change"]
        if lc:
            parts.append("<p><b>Latest change #" + str(lc["id"]) + "</b> at "
                         + esc(str(lc["created_at"])) + " (similarity "
                         + f"{lc['similarity']:.1f}%)</p>")
            diff = lc.get("diff_text") or ""
            if len(diff) > 1200:
                diff = diff[:1200] + "\n... (truncated)"
            parts.append(
                "<pre style='background:#f6f6f6;padding:8px;border-radius:4px;"
                "white-space:pre-wrap;'>" + esc(diff) + "</pre>"
            )
        else:
            parts.append("<p><i>No changes recorded yet.</i></p>")

        if sec["kind"] == "product":
            lp = sec["latest_price"]
            if lp:
                cur = lp.get("currency") or ""
                parts.append("<p><b>Latest price:</b> " + esc(cur) + " "
                             + f"{lp['price']:.2f}" + " at "
                             + esc(str(lp["recorded_at"])) + "</p>")
            if sec["prices"]:
                parts.append("<p><b>Recent price history:</b></p><ul>")
                for h in sec["prices"]:
                    cur = h.get("currency") or ""
                    parts.append("<li>" + esc(str(h["recorded_at"])) + ": "
                                 + esc(cur) + " " + f"{h['price']:.2f}</li>")
                parts.append("</ul>")

        if sec["snapshot_excerpt"]:
            parts.append(
                "<p><b>Current page excerpt:</b></p>"
                "<pre style='background:#f6f6f6;padding:8px;border-radius:4px;"
                "white-space:pre-wrap;'>" + esc(sec["snapshot_excerpt"]) + "</pre>"
            )

    parts.append("</body></html>")
    return "".join(parts)


def dispatch(watcher_id: int | None, kind: str, message: str,
             channels: list[str] | None = None) -> list[dict]:
    channels = channels or _channels()
    results = []
    for ch in channels:
        ch = ch.lower().strip()
        if ch == "in_app":
            ok, info = send_in_app(message)
        elif ch == "whatsapp":
            ok, info = send_whatsapp(f"[{kind}] {message}")
        elif ch == "email":
            ok, info = send_email(f"[WebTrackingBot] {kind}", message)
        else:
            continue
        db.add_alert_log(watcher_id, kind, message, ch, int(ok))
        results.append({"channel": ch, "ok": ok, "info": info})
    return results


def send_overview_email(extra_note: str = "") -> list[dict]:
    ov = build_overview()
    base_text = overview_to_text(ov, extra_note)

    ai_summary = None
    try:
        enabled = bool(db.get_setting("overview_llm_summary", True))
        if enabled and llm_summary.is_configured():
            ai_summary = llm_summary.summarize_overview_text(base_text)
    except Exception:
        ai_summary = None

    text_body = base_text
    if ai_summary:
        text_body = ("AI SUMMARY:\n" + ai_summary + "\n\n" + base_text)

    html_body = overview_to_html(ov, extra_note, ai_summary=ai_summary)
    subject = "[WebTrackingBot] Overview Report - " + ov["generated_at"]
    ok, info = send_email(subject, text_body, html_body)

    s = ov["stats"]
    summary = ("Overview report: " + str(s["watchers"]) + " watchers, "
               + str(s["change_logs"]) + " changes, "
               + str(s["price_history"]) + " price records")
    if ai_summary:
        summary += " (with AI summary)"
    db.add_alert_log(None, "overview", summary, "email", int(ok))
    results = [{"channel": "email", "ok": ok, "info": info}]

    if "in_app" in _channels():
        ok2, info2 = send_in_app("Overview email sent to " + _cfg("alert_email_to"))
        db.add_alert_log(None, "overview", summary, "in_app", int(ok2))
        results.append({"channel": "in_app", "ok": ok2, "info": info2})

    return results


def notify(watcher_id: int, kind: str, short_message: str,
           extra_note: str = "") -> list[dict]:
    if bool(db.get_setting("digest_on_change", False)):
        res = dispatch(watcher_id, kind, short_message, channels=["in_app"])
        res += send_overview_email(extra_note=extra_note or short_message)
        return res
    return dispatch(watcher_id, kind, short_message)


def send_test_alert() -> list[dict]:
    configured = _channels()
    channels = list(dict.fromkeys(configured + ["in_app"]))
    return dispatch(None, "test", "✅ Test alert from Web Tracking Bot.", channels=channels)