"""Product price extraction, multi-source market reference, verdicts, diff logging."""

from __future__ import annotations

import json
import re
from typing import Optional, Tuple

from bs4 import BeautifulSoup

import db
import monitor

FAIR_MAX_PCT = 5.0
SLIGHTLY_HIGH_MAX_PCT = 15.0

CURRENCY_MAP = {
    "$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY",
    "rs": "PKR", "pkr": "PKR", "usd": "USD", "eur": "EUR",
    "gbp": "GBP", "inr": "INR",
}

PRICE_RE = re.compile(
    r"(?:Rs\.?|PKR|USD|EUR|GBP|INR|\$|€|£|₹|¥)\s*([0-9][0-9.,]*)",
    re.IGNORECASE,
)

CSS_SELECTORS = [
    "[itemprop='price']", ".price", ".product-price", ".price-current",
    ".sale-price", ".a-price .a-offscreen", "#priceblock_ourprice", "[data-price]",
]


def parse_price(raw: Optional[str]) -> Optional[float]:
    if raw is None:
        return None
    s = re.sub(r"[^\d.,]", "", str(raw).strip())
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        if re.search(r",\d{2}$", s):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def detect_currency(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    low = str(raw).lower()
    for sym, code in CURRENCY_MAP.items():
        if sym in low:
            return code
    return None


def _walk_json(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk_json(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_json(v)


def _price_from_jsonld(soup: BeautifulSoup) -> Tuple[Optional[float], Optional[str]]:
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for node in _walk_json(data):
            if "price" in node and not isinstance(node.get("price"), (dict, list)):
                price = parse_price(str(node["price"]))
                if price is not None:
                    currency = (detect_currency(str(node.get("priceCurrency", "")))
                                or str(node.get("priceCurrency", "")).upper() or None)
                    return price, currency
            if "lowPrice" in node:
                price = parse_price(str(node["lowPrice"]))
                if price is not None:
                    return price, str(node.get("priceCurrency", "")).upper() or None
    return None, None


def _meta_price(soup: BeautifulSoup) -> Tuple[Optional[float], Optional[str]]:
    for attrs in (
        {"property": "product:price:amount"}, {"property": "og:price:amount"},
        {"name": "product:price:amount"}, {"itemprop": "price"},
        {"name": "twitter:data1"},
    ):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            price = parse_price(tag["content"])
            if price is not None:
                currency = None
                for cur_attrs in (
                    {"property": "product:price:currency"},
                    {"property": "og:price:currency"},
                    {"itemprop": "priceCurrency"},
                ):
                    ctag = soup.find("meta", attrs=cur_attrs)
                    if ctag and ctag.get("content"):
                        currency = (detect_currency(ctag["content"])
                                    or ctag["content"].strip().upper())
                        break
                return price, currency
    return None, None


def extract_price(soup: BeautifulSoup, html: str) -> Tuple[Optional[float], Optional[str]]:
    p, c = _price_from_jsonld(soup)
    if p is not None:
        return p, c
    p, c = _meta_price(soup)
    if p is not None:
        return p, c
    for selector in CSS_SELECTORS:
        el = soup.select_one(selector)
        if not el:
            continue
        raw = el.get("content") or el.get("data-price") or el.get_text(" ", strip=True)
        price = parse_price(raw)
        if price is not None:
            return price, detect_currency(raw)
    m = PRICE_RE.search(html)
    if m:
        return parse_price(m.group(1)), detect_currency(m.group(0))
    return None, None


def extract_title(soup: BeautifulSoup) -> Optional[str]:
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        return og["content"].strip()
    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True):
        return h1.get_text(strip=True)
    if soup.title and soup.title.string:
        return soup.title.string.strip()
    return None


def extract_product_info(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    price, currency = extract_price(soup, html)
    return {"title": extract_title(soup), "price": price, "currency": currency}


def compute_verdict(price: float, reference: Optional[float],
                    fair_pct: float = FAIR_MAX_PCT,
                    slightly_pct: float = SLIGHTLY_HIGH_MAX_PCT) -> Tuple[str, Optional[float]]:
    if reference is None or reference <= 0:
        return "No Reference", None
    delta = (price - reference) / reference * 100.0
    if delta <= fair_pct:
        return "Fair", delta
    if delta <= slightly_pct:
        return "Slightly High", delta
    return "Overpriced", delta


def fetch_market_prices(watcher_id: int, use_playwright: bool = False) -> list[dict]:
    out = []
    for src in db.list_market_sources(watcher_id):
        if not src["active"]:
            continue
        try:
            html = monitor.fetch_html(src["url"], use_playwright=use_playwright)
            info = extract_product_info(html)
            if info["price"] is not None:
                out.append({
                    "label": src["label"], "url": src["url"],
                    "price": info["price"], "currency": info["currency"],
                })
        except Exception:
            continue
    return out


def check_price(watcher_id: int, use_playwright: bool = False,
                market_reference: Optional[float] = None,
                history_window: int = 30) -> dict:
    watcher = db.get_watcher(watcher_id)
    if not watcher:
        return {"ok": False, "error": "Watcher not found"}

    try:
        html = monitor.fetch_html(watcher["url"], use_playwright=use_playwright)
        info = extract_product_info(html)
    except Exception as e:
        db.update_watcher_status(watcher_id, f"error: {e}")
        return {"ok": False, "error": str(e)}

    if info["price"] is None:
        db.update_watcher_status(watcher_id, "error: price not found")
        return {"ok": False, "error": "Price not found on page", "title": info["title"]}

    prior_prices = [r["price"] for r in db.get_price_history(watcher_id, limit=history_window)
                    if r["price"] is not None]
    last_records = db.get_price_history(watcher_id, limit=1)
    last_rec = last_records[-1] if last_records else None

    market_prices = fetch_market_prices(watcher_id, use_playwright=use_playwright)

    if market_reference is not None and market_reference > 0:
        reference = float(market_reference)
        ref_source = "manual override"
    elif market_prices:
        reference = sum(m["price"] for m in market_prices) / len(market_prices)
        ref_source = f"market average ({len(market_prices)} sources)"
    elif prior_prices:
        reference = sum(prior_prices) / len(prior_prices)
        ref_source = f"historical average (n={len(prior_prices)})"
    else:
        reference = None
        ref_source = "no reference available"

    verdict, delta = compute_verdict(info["price"], reference)
    cur_c = info.get("currency") or ""
    cur_line = "Price: " + cur_c + " " + f"{info['price']:.2f}"

    # First baseline snapshot
    if last_rec is None:
        db.save_snapshot(watcher_id, monitor.sha256_text(cur_line), cur_line, "price")
    else:
        old_c = last_rec.get("currency") or ""
        old_line = "Price: " + old_c + " " + f"{last_rec['price']:.2f}"
        if abs(last_rec["price"] - info["price"]) > 1e-9:
            diff = monitor.line_diff(old_line, cur_line)
            sim = monitor.similarity(old_line, cur_line)
            db.add_change_log(
                watcher_id,
                "price:" + f"{last_rec['price']:.2f}",
                "price:" + f"{info['price']:.2f}",
                sim,
                diff,
            )
            db.save_snapshot(watcher_id, monitor.sha256_text(cur_line), cur_line, "price")

    db.add_price_record(watcher_id, info["title"], info["price"], info["currency"], watcher["url"])

    status = "price: " + verdict + " (" + cur_c + " " + f"{info['price']:.2f})"
    db.update_watcher_status(watcher_id, status)

    return {
        "ok": True,
        "title": info["title"],
        "price": info["price"],
        "currency": info["currency"],
        "reference": reference,
        "reference_source": ref_source,
        "market_prices": market_prices,
        "delta_pct": delta,
        "verdict": verdict,
    }