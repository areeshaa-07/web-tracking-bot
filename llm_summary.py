"""OpenAI-compatible LLM helper (Gemini) - summary + chat."""

from __future__ import annotations

import os

import db


def _cfg(key: str, default: str = "") -> str:
    val = db.get_setting(key)
    if val is None or val == "":
        val = os.environ.get(key.upper(), default)
    return str(val)


def is_configured() -> bool:
    return bool(_cfg("llm_api_key"))


def summarize_diff(diff_text: str, watcher_name: str = "") -> str | None:
    api_key = _cfg("llm_api_key")
    if not api_key:
        return None

    base_url = _cfg("llm_base_url", "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
    model = _cfg("llm_model", "gemini-3.5-flash-lite")
    snippet = (diff_text or "")[:4000]

    prompt = "\n".join([
        "You summarize website change diffs for a monitoring bot.",
        "Watcher: " + watcher_name,
        "Diff:",
        "```",
        snippet,
        "```",
        "Return 1-3 short bullet points describing what changed. Ignore noise.",
    ])

    try:
        import requests
        resp = requests.post(
            base_url + "/chat/completions",
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2},
            timeout=45,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return "(LLM summary failed: " + str(e) + ")"


def chat(messages: list[dict], context: str = "") -> str:
    api_key = _cfg("llm_api_key")
    if not api_key:
        return "⚠️ LLM API key not configured. Please add it in ⚙️ Settings."

    base_url = _cfg("llm_base_url", "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
    model = _cfg("llm_model", "gemini-3.5-flash-lite")

    system_msg = (
        "You are a helpful assistant for the Web Tracking Bot (Intelligent Agent). "
        "You answer questions about the watched page, latest diffs, price history, and verdicts. "
        "IMPORTANT: The agent JUST performed a fresh SENSE check before this message, so the "
        "LATEST SNAPSHOT and CURRENT STATUS in CONTEXT are up to date. "
        "If the last check status says 'unchanged', explain that the page currently matches the "
        "saved snapshot (no NEW change right now), and if a 'RECENT CHANGE LOGS' section has an "
        "earlier diff, quote that as the last historical change with old -> new values. "
        "If status says 'changed', quote the latest diff old -> new values clearly. "
        "For products, state current price, reference price, and verdict (Fair / Slightly High / Overpriced). "
        "Reply in the same language the user used (Urdu, Roman Urdu, or English). "
        "Keep answers concise (1-3 sentences) and plain text."
    )
    if context:
        system_msg = system_msg + "\n\nCONTEXT:\n" + context

    full_messages = [{"role": "system", "content": system_msg}] + list(messages)

    try:
        import requests
        resp = requests.post(
            base_url + "/chat/completions",
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
            json={"model": model, "messages": full_messages, "temperature": 0.3},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return (content or "(empty response)").strip()
    except Exception as e:
        return "⚠️ Chat failed: " + str(e)