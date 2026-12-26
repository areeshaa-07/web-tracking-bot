"""OpenAI-compatible LLM helper (Gemini) - diff summary, overview summary, chat."""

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


def _chat(messages: list[dict], temperature: float = 0.3,
          timeout: int = 60) -> tuple[str | None, str | None]:
    api_key = _cfg("llm_api_key")
    if not api_key:
        return None, "LLM API key not configured."
    base_url = _cfg(
        "llm_base_url",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    ).rstrip("/")
    model = _cfg("llm_model", "gemini-3.5-flash-lite")
    try:
        import requests
        resp = requests.post(
            base_url + "/chat/completions",
            headers={
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": messages,
                "temperature": temperature,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return (content or "").strip(), None
    except Exception as e:
        return None, str(e)


def summarize_diff(diff_text: str, watcher_name: str = "") -> str | None:
    if not is_configured():
        return None
    snippet = (diff_text or "")[:4000]
    prompt = "\n".join([
        "You summarize website change diffs for a monitoring bot.",
        "Watcher: " + watcher_name,
        "Diff:",
        "```",
        snippet,
        "```",
        "Return 1-3 short bullet points describing what changed. Ignore noise.",
        "Plain text, no markdown headers.",
    ])
    content, err = _chat([{"role": "user", "content": prompt}], temperature=0.2)
    if err:
        return "(LLM summary failed: " + err + ")"
    return content or "(empty summary)"


def summarize_overview_text(report_text: str) -> str | None:
    if not is_configured():
        return None
    snippet = (report_text or "")[:4000]
    prompt = "\n".join([
        "You are summarizing a Web Tracking Bot overview report for the user.",
        "Write a very short executive summary: 2-4 concise lines or bullet points.",
        "Focus on: which watcher changed, key old->new values, and price verdicts "
        "(Fair / Slightly High / Overpriced).",
        "If nothing changed, say: 'No new changes; all watchers unchanged.'",
        "Plain text, no markdown headers. Match language (English unless the report is Urdu).",
        "",
        "REPORT:",
        snippet,
    ])
    content, err = _chat([{"role": "user", "content": prompt}], temperature=0.2)
    if err:
        return None
    text = (content or "").strip()
    return text or None


def chat(messages: list[dict], context: str = "") -> str:
    api_key = _cfg("llm_api_key")
    if not api_key:
        return "⚠️ LLM API key not configured. Please add it in ⚙️ Settings."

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
    content, err = _chat(full_messages, temperature=0.3, timeout=60)
    if err:
        return "⚠️ Chat failed: " + err
    return content or "(empty response)"