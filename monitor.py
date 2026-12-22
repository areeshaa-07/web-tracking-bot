"""Fetching, cleaning, keyword-scoped hashing, diffing and change detection."""

from __future__ import annotations

import difflib
import hashlib

import requests
from bs4 import BeautifulSoup

import db

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_NOISE_TAGS = ["script", "style", "noscript", "svg", "header", "footer", "nav", "aside", "form"]


def _fetch_with_playwright(url: str, timeout: int = 15) -> str:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=DEFAULT_HEADERS["User-Agent"])
        page.goto(url, timeout=timeout * 1000, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        html = page.content()
        browser.close()
        return html


def fetch_html(url: str, timeout: int = 15, use_playwright: bool = False) -> str:
    if use_playwright:
        return _fetch_with_playwright(url, timeout)
    try:
        session = requests.Session()
        if "127.0.0.1" in url or "localhost" in url:
            session.trust_env = False  # bypass proxy/VPN for local demo server
        r = session.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
        r.raise_for_status()
        return r.text
    except requests.RequestException as first_err:
        try:
            import importlib.util
            if importlib.util.find_spec("playwright") is not None:
                return _fetch_with_playwright(url, timeout)
        except Exception:
            pass
        raise RuntimeError(f"Fetch failed for {url}: {first_err}") from first_err

def extract_clean_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_NOISE_TAGS):
        tag.decompose()
    raw = soup.get_text(separator="\n")
    lines = [ln.strip() for ln in raw.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines)


def apply_keyword_scope(text: str, keywords: str) -> str:
    if not keywords or not keywords.strip():
        return text
    kws = [k.strip().lower() for k in keywords.split(",") if k.strip()]
    if not kws:
        return text
    lines = [ln for ln in text.splitlines() if any(kw in ln.lower() for kw in kws)]
    return "\n".join(lines)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def similarity(a: str, b: str) -> float:
    if not a and not b:
        return 100.0
    return round(difflib.SequenceMatcher(None, a, b).ratio() * 100.0, 2)


def line_diff(old: str, new: str, context: int = 3) -> str:
    diff_lines = difflib.unified_diff(
        old.splitlines(), new.splitlines(),
        fromfile="previous", tofile="current",
        lineterm="", n=context,
    )
    return "\n".join(diff_lines)


def filter_added_lines(diff_text: str, keyword: str) -> str:
    kw = keyword.lower().strip()
    if not kw:
        return diff_text
    hits = [
        ln for ln in diff_text.splitlines()
        if ln.startswith("+") and not ln.startswith("+++") and kw in ln.lower()
    ]
    return "\n".join(hits) if hits else "(no added lines matched keyword)"


def check_watcher(watcher_id: int, use_playwright: bool = False,
                  similarity_threshold: float = 100.0) -> dict:
    watcher = db.get_watcher(watcher_id)
    if not watcher:
        return {"ok": False, "error": "Watcher not found"}

    keywords = watcher.get("keywords") or ""
    scope = "keyword" if keywords.strip() else "full"

    try:
        html = fetch_html(watcher["url"], use_playwright=use_playwright)
        full_text = extract_clean_text(html)
        text = apply_keyword_scope(full_text, keywords) if scope == "keyword" else full_text
    except Exception as e:
        db.update_watcher_status(watcher_id, f"error: {e}")
        return {"ok": False, "error": str(e)}

    if not text.strip():
        msg = "no keyword matches" if scope == "keyword" else "empty page text"
        db.update_watcher_status(watcher_id, f"error: {msg}")
        return {"ok": False, "error": msg}

    new_hash = sha256_text(text)
    latest = db.get_latest_snapshot(watcher_id)

    if latest is None:
        db.save_snapshot(watcher_id, new_hash, text, scope)
        db.update_watcher_status(watcher_id, "baseline", new_hash)
        return {"ok": True, "changed": False, "status": "baseline",
                "similarity": 100.0, "diff": "", "new_hash": new_hash}

    if (latest.get("scope") or "full") != scope:
        db.save_snapshot(watcher_id, new_hash, text, scope)
        db.update_watcher_status(watcher_id, "baseline (scope changed)", new_hash)
        return {"ok": True, "changed": False, "status": "baseline",
                "similarity": 100.0, "diff": "", "new_hash": new_hash}

    if latest["text_hash"] == new_hash:
        db.update_watcher_status(watcher_id, "unchanged", new_hash)
        return {"ok": True, "changed": False, "status": "unchanged",
                "similarity": 100.0, "diff": "", "new_hash": new_hash}

    sim = similarity(latest["content"], text)
    diff = line_diff(latest["content"], text)
    db.save_snapshot(watcher_id, new_hash, text, scope)

    if sim >= similarity_threshold:
        db.update_watcher_status(watcher_id, "minor change", new_hash)
        return {"ok": True, "changed": False, "status": "minor change",
                "similarity": sim, "diff": diff, "new_hash": new_hash}

    db.add_change_log(watcher_id, latest["text_hash"], new_hash, sim, diff)
    db.update_watcher_status(watcher_id, "changed", new_hash)
    return {"ok": True, "changed": True, "status": "changed",
            "similarity": sim, "diff": diff, "new_hash": new_hash}