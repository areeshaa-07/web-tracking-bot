"""Alert dispatcher: local in_app (always works) + optional Telegram/Slack/Webhook/Email."""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage

import requests

import db


def _cfg(key: str, default: str = "") -> str:
    val = db.get_setting(key)
    if val is None or val == "":
        val = os.environ.get(key.upper(), default)
    return str(val)


def _channels() -> list[str]:
    raw = _cfg("alert_channels", "in_app")
    return [c.strip().lower() for c in str(raw).split(",") if c.strip()]


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------

def send_in_app(message: str) -> tuple[bool, str]:
    """Local dashboard alert — screen par popup bhi dikhata hai."""
    try:
        import streamlit as st
        st.session_state.setdefault("in_app_popup", []).append(message)
    except Exception:
        pass
    return True, "shown in dashboard"


def send_telegram(text: str) -> tuple[bool, str]:
    token = _cfg("telegram_bot_token")
    chat = _cfg("telegram_chat_id")
    if not token or not chat:
        return False, "missing telegram_bot_token / telegram_chat_id"
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text, "disable_web_page_preview": True},
            timeout=15,
        )
        r.raise_for_status()
        return True, "sent to Telegram"
    except Exception as e:
        return False, str(e)


def send_slack(text: str) -> tuple[bool, str]:
    url = _cfg("slack_webhook_url")
    if not url:
        return False, "missing slack_webhook_url"
    try:
        r = requests.post(url, json={"text": text}, timeout=15)
        r.raise_for_status()
        return True, "sent to Slack"
    except Exception as e:
        return False, str(e)


def send_webhook(payload: dict) -> tuple[bool, str]:
    url = _cfg("generic_webhook_url")
    if not url:
        return False, "missing generic_webhook_url"
    try:
        r = requests.post(url, json=payload, timeout=15)
        r.raise_for_status()
        return True, "sent to webhook"
    except Exception as e:
        return False, str(e)


def send_email(subject: str, body: str) -> tuple[bool, str]:
    host = _cfg("smtp_host")
    to = _cfg("alert_email_to")
    if not host or not to:
        return False, "missing smtp_host / alert_email_to"
    port = int(_cfg("smtp_port", "587") or 587)
    user = _cfg("smtp_user")
    pwd = _cfg("smtp_password")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user or "webtrackingbot@localhost"
    msg["To"] = to
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls()
            if user and pwd:
                s.login(user, pwd)
            s.send_message(msg)
        return True, "email sent"
    except Exception as e:
        return False, str(e)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def dispatch(watcher_id: int | None, kind: str, message: str,
             channels: list[str] | None = None) -> list[dict]:
    channels = channels or _channels()
    results = []
    for ch in channels:
        if ch == "in_app":
            ok, info = send_in_app(message)
        elif ch == "telegram":
            ok, info = send_telegram(f"[{kind}] {message}")
        elif ch == "slack":
            ok, info = send_slack(f"*[WebTrackingBot {kind}]*\n{message}")
        elif ch == "webhook":
            ok, info = send_webhook({"watcher_id": watcher_id, "kind": kind, "message": message})
        elif ch == "email":
            ok, info = send_email(f"[WebTrackingBot] {kind}", message)
        else:
            continue
        db.add_alert_log(watcher_id, kind, message, ch, int(ok))
        results.append({"channel": ch, "ok": ok, "info": info})
    return results


def send_test_alert() -> list[dict]:
    """Always succeeds on in_app; also tests any other configured channels."""
    configured = set(_channels())
    configured.add("in_app")
    return dispatch(None, "test", "✅ Test alert from Web Tracking Bot.", channels=list(configured))